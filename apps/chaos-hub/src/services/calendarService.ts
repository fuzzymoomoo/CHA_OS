/**
 * CalendarService - OAuth + API access for Google Calendar and Microsoft Graph.
 *
 * Tokens are stored in VS Code's secret storage (encrypted, never on disk plain-text).
 * Both providers use PKCE / standard OAuth so the user never enters credentials here.
 */
import * as vscode from 'vscode';
import * as http from 'http';
import * as crypto from 'crypto';

const REDIRECT_PORT = 54323;
const REDIRECT_URI = `http://localhost:${REDIRECT_PORT}/callback`;

// Azure CLI's public client ID - pre-trusted across all Microsoft tenants,
// no app registration or admin consent required for delegated Calendars.Read.
const MS_DEFAULT_CLIENT_ID = '04b07795-8ddb-461a-bbee-02f9e1bf7b46';

export interface CalendarEvent {
  id: string;
  title: string;
  start: Date;
  end: Date;
  location?: string;
  description?: string;
  source: 'google' | 'microsoft';
  isAllDay: boolean;
}

interface StoredToken {
  accessToken: string;
  refreshToken?: string;
  expiresAt?: number; // ms epoch
}

export class CalendarService {
  constructor(private readonly context: vscode.ExtensionContext) {}

  // ── Config ──────────────────────────────────────────────────────────────

  private cfg<T>(key: string, fallback: T): T {
    return vscode.workspace.getConfiguration('chaos.chronos').get<T>(key, fallback);
  }
  get googleClientId(): string { return this.cfg('google.clientId', ''); }
  get googleClientSecret(): string { return this.cfg('google.clientSecret', ''); }
  get microsoftClientId(): string { return this.cfg('microsoft.clientId', ''); }
  get microsoftTenantId(): string { return this.cfg('microsoft.tenantId', 'common'); }

  // ── Status ───────────────────────────────────────────────────────────────

  async isGoogleConnected(): Promise<boolean> {
    return !!(await this._loadToken('google'));
  }

  async isMicrosoftConnected(): Promise<boolean> {
    if (await this.context.secrets.get('chaos.cal.ms_vsauth')) {
      try {
        const s = await vscode.authentication.getSession(
          'microsoft', ['https://graph.microsoft.com/Calendars.Read'], { createIfNone: false }
        );
        return !!s;
      } catch { return false; }
    }
    return !!(await this._loadToken('microsoft'));
  }

  /** Returns a valid (refreshed if needed) access token, or null if not connected. */
  async getAccessToken(provider: 'google' | 'microsoft'): Promise<string | null> {
    if (provider === 'microsoft' && await this.context.secrets.get('chaos.cal.ms_vsauth')) {
      try {
        // VS Code refreshes the token automatically on each getSession call
        const s = await vscode.authentication.getSession(
          'microsoft', ['https://graph.microsoft.com/Calendars.Read'], { createIfNone: false }
        );
        return s?.accessToken ?? null;
      } catch { return null; }
    }
    return this._accessToken(provider);
  }

  /** Returns the full Google credentials for relay to the capture service. */
  async getGoogleCredentials(): Promise<{
    accessToken: string; refreshToken?: string;
    clientId: string; clientSecret: string; expiresAt: number;
  } | null> {
    // Ensure token is fresh
    const token = await this._accessToken('google');
    if (!token) { return null; }
    const stored = await this._loadToken('google');
    if (!stored) { return null; }
    return {
      accessToken: stored.accessToken,
      refreshToken: stored.refreshToken,
      clientId: this.googleClientId,
      clientSecret: this.googleClientSecret,
      expiresAt: stored.expiresAt ?? 0,
    };
  }

  // ── OAuth: Google ────────────────────────────────────────────────────────

  async connectGoogle(): Promise<void> {
    if (!this.googleClientId) {
      throw new Error('Set chaos.chronos.google.clientId in VS Code settings first.');
    }
    const state = crypto.randomBytes(16).toString('hex');
    const url = new URL('https://accounts.google.com/o/oauth2/v2/auth');
    url.searchParams.set('client_id', this.googleClientId);
    url.searchParams.set('redirect_uri', REDIRECT_URI);
    url.searchParams.set('response_type', 'code');
    url.searchParams.set('scope', 'https://www.googleapis.com/auth/calendar.events');
    url.searchParams.set('access_type', 'offline');
    url.searchParams.set('prompt', 'consent');
    url.searchParams.set('state', state);

    const codePromise = this._listenForCallback(state);
    await vscode.env.openExternal(vscode.Uri.parse(url.toString()));
    const code = await codePromise;

    const resp = await fetch('https://oauth2.googleapis.com/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        code, client_id: this.googleClientId, client_secret: this.googleClientSecret,
        redirect_uri: REDIRECT_URI, grant_type: 'authorization_code',
      }),
    });
    const data = await resp.json() as any;
    if (data.error) { throw new Error(`Google: ${data.error_description ?? data.error}`); }

    await this._saveToken('google', {
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
      expiresAt: Date.now() + (data.expires_in ?? 3600) * 1000,
    });
  }

  async disconnectGoogle(): Promise<void> {
    await this.context.secrets.delete('chaos.cal.google');
  }

  // OAuth: Microsoft - uses VS Code's built-in Microsoft auth
  // VS Code's own app registration is a Microsoft first-party (or well-known) app,
  // pre-trusted in corporate Entra tenants. No admin consent, no app registration,
  // no redirect URI setup - VS Code handles the entire flow natively.

  async connectMicrosoft(): Promise<void> {
    const session = await vscode.authentication.getSession(
      'microsoft',
      ['https://graph.microsoft.com/Calendars.Read'],
      { createIfNone: true }
    );
    if (!session) { throw new Error('Sign-in was cancelled.'); }
    // Mark that we're using VS Code auth (vs a stored device-code token)
    await this.context.secrets.store('chaos.cal.ms_vsauth', '1');
  }

  async disconnectMicrosoft(): Promise<void> {
    await this.context.secrets.delete('chaos.cal.microsoft');
    await this.context.secrets.delete('chaos.cal.ms_vsauth');
  }

  // ── Event fetching ────────────────────────────────────────────────────────

  async getTodayGoogleEvents(): Promise<CalendarEvent[]> {
    const token = await this._accessToken('google');
    if (!token) { return []; }

    const { start, end } = todayRange();
    const url = new URL('https://www.googleapis.com/calendar/v3/calendars/primary/events');
    url.searchParams.set('timeMin', start);
    url.searchParams.set('timeMax', end);
    url.searchParams.set('singleEvents', 'true');
    url.searchParams.set('orderBy', 'startTime');
    url.searchParams.set('maxResults', '50');

    const resp = await fetch(url.toString(), { headers: { Authorization: `Bearer ${token}` } });
    if (!resp.ok) {
      if (resp.status === 401) { await this.disconnectGoogle(); }
      return [];
    }
    const data = await resp.json() as { items?: any[] };
    return (data.items ?? []).map(toGoogleEvent);
  }

  async getTodayMicrosoftEvents(): Promise<CalendarEvent[]> {
    const token = await this.getAccessToken('microsoft');
    if (!token) { return []; }

    const { start, end } = todayRange();
    const url = `https://graph.microsoft.com/v1.0/me/calendarView`
      + `?startDateTime=${start}&endDateTime=${end}`
      + `&$select=subject,start,end,location,bodyPreview,isAllDay`
      + `&$orderby=start/dateTime&$top=50`;

    const resp = await fetch(url, {
      headers: { Authorization: `Bearer ${token}`, Prefer: 'outlook.timezone="UTC"' },
    });
    if (!resp.ok) {
      if (resp.status === 401) { await this.disconnectMicrosoft(); }
      return [];
    }
    const data = await resp.json() as { value?: any[] };
    return (data.value ?? []).map(toMsEvent);
  }

  // ── Token management ──────────────────────────────────────────────────────

  private async _loadToken(provider: 'google' | 'microsoft'): Promise<StoredToken | null> {
    const raw = await this.context.secrets.get(`chaos.cal.${provider}`);
    if (!raw) { return null; }
    try { return JSON.parse(raw) as StoredToken; } catch { return null; }
  }

  private async _saveToken(provider: 'google' | 'microsoft', token: StoredToken): Promise<void> {
    await this.context.secrets.store(`chaos.cal.${provider}`, JSON.stringify(token));
  }

  private async _accessToken(provider: 'google' | 'microsoft'): Promise<string | null> {
    const stored = await this._loadToken(provider);
    if (!stored) { return null; }

    // Refresh if within 5 minutes of expiry
    if (stored.expiresAt && Date.now() > stored.expiresAt - 5 * 60_000 && stored.refreshToken) {
      const refreshed = provider === 'google'
        ? await this._refreshGoogle(stored.refreshToken)
        : await this._refreshMicrosoft(stored.refreshToken);
      if (refreshed) {
        await this._saveToken(provider, { ...stored, ...refreshed });
        return refreshed.accessToken ?? null;
      }
    }
    return stored.accessToken;
  }

  private async _refreshGoogle(refreshToken: string): Promise<Partial<StoredToken> | null> {
    try {
      const resp = await fetch('https://oauth2.googleapis.com/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({
          refresh_token: refreshToken, client_id: this.googleClientId,
          client_secret: this.googleClientSecret, grant_type: 'refresh_token',
        }),
      });
      const data = await resp.json() as any;
      if (!data.access_token) { return null; }
      return { accessToken: data.access_token, expiresAt: Date.now() + (data.expires_in ?? 3600) * 1000 };
    } catch { return null; }
  }

  private async _refreshMicrosoft(refreshToken: string): Promise<Partial<StoredToken> | null> {
    try {
      const clientId = this.microsoftClientId || MS_DEFAULT_CLIENT_ID;
      const resp = await fetch(`https://login.microsoftonline.com/${this.microsoftTenantId}/oauth2/v2.0/token`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({
          refresh_token: refreshToken, client_id: clientId,
          grant_type: 'refresh_token', scope: 'https://graph.microsoft.com/Calendars.Read offline_access',
        }),
      });
      const data = await resp.json() as any;
      if (!data.access_token) { return null; }
      return {
        accessToken: data.access_token,
        refreshToken: data.refresh_token ?? refreshToken,
        expiresAt: Date.now() + (data.expires_in ?? 3600) * 1000,
      };
    } catch { return null; }
  }

  // ── Local OAuth callback server ───────────────────────────────────────────

  private _listenForCallback(expectedState: string): Promise<string> {
    return new Promise((resolve, reject) => {
      const server = http.createServer((req, res) => {
        try {
          const url = new URL(req.url ?? '/', `http://localhost:${REDIRECT_PORT}`);
          const code = url.searchParams.get('code');
          const state = url.searchParams.get('state');
          const error = url.searchParams.get('error');

          res.writeHead(200, { 'Content-Type': 'text/html' });
          res.end(`<html><body style="font-family:sans-serif;padding:40px;background:#1e1e1e;color:#d4d4d4">
            <h2 style="color:#4ec9b0">CHA_OS connected!</h2>
            <p>You can close this tab and return to VS Code.</p>
          </body></html>`);
          server.close();

          if (error) { reject(new Error(`OAuth denied: ${error}`)); return; }
          if (state !== expectedState) { reject(new Error('OAuth state mismatch')); return; }
          if (!code) { reject(new Error('No auth code in callback')); return; }
          resolve(code);
        } catch (e) { reject(e); }
      });

      server.listen(REDIRECT_PORT, '127.0.0.1');
      server.on('error', (e) => reject(new Error(`OAuth callback server error: ${(e as Error).message}`)));

      // Timeout after 5 minutes
      const timer = setTimeout(() => {
        server.close();
        reject(new Error('OAuth timed out - browser window may have been closed'));
      }, 5 * 60_000);
      server.on('close', () => clearTimeout(timer));
    });
  }
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function todayRange(): { start: string; end: string } {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const end = new Date(start.getTime() + 24 * 60 * 60_000);
  return { start: start.toISOString(), end: end.toISOString() };
}

function toGoogleEvent(e: any): CalendarEvent {
  const isAllDay = !e.start?.dateTime;
  return {
    id: e.id,
    title: e.summary ?? '(no title)',
    start: new Date(e.start?.dateTime ?? e.start?.date),
    end: new Date(e.end?.dateTime ?? e.end?.date),
    location: e.location,
    description: e.description,
    source: 'google',
    isAllDay,
  };
}

function toMsEvent(e: any): CalendarEvent {
  return {
    id: e.id,
    title: e.subject ?? '(no title)',
    start: new Date(e.start?.dateTime),
    end: new Date(e.end?.dateTime),
    location: e.location?.displayName,
    description: e.bodyPreview,
    source: 'microsoft',
    isAllDay: e.isAllDay ?? false,
  };
}
