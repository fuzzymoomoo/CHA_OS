import * as vscode from 'vscode';

const CAPTURE_URL = 'http://127.0.0.1:8765';

type ChronosMessage = {
  type: 'ready' | 'refresh';
};

export class ChronosWindowProvider {
  private panel: vscode.WebviewPanel | undefined;

  constructor(
    private readonly extensionUri: vscode.Uri,
  ) {}

  async show(): Promise<void> {
    if (this.panel) {
      this.panel.reveal();
      return;
    }

    this.panel = vscode.window.createWebviewPanel(
      'chaos.chronos',
      'Chronos',
      vscode.ViewColumn.One,
      {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [
          vscode.Uri.joinPath(this.extensionUri, 'media'),
          vscode.Uri.joinPath(this.extensionUri, 'node_modules', '@fullcalendar'),
        ],
      }
    );

    this.panel.onDidDispose(() => {
      this.panel = undefined;
    });

    this.panel.webview.onDidReceiveMessage((msg: ChronosMessage) => {
      if (msg.type === 'ready' || msg.type === 'refresh') {
        void this.panel?.webview.postMessage({ type: 'loadEvents', captureUrl: CAPTURE_URL });
      }
    });

    const webview = this.panel.webview;
    const logoUri = webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'chaos-logo.png'));
    const coreJsUri = webview.asWebviewUri(
      vscode.Uri.joinPath(this.extensionUri, 'node_modules', '@fullcalendar', 'core', 'index.global.min.js')
    );
    const dayGridJsUri = webview.asWebviewUri(
      vscode.Uri.joinPath(this.extensionUri, 'node_modules', '@fullcalendar', 'daygrid', 'index.global.min.js')
    );
    const timeGridJsUri = webview.asWebviewUri(
      vscode.Uri.joinPath(this.extensionUri, 'node_modules', '@fullcalendar', 'timegrid', 'index.global.min.js')
    );
    const listJsUri = webview.asWebviewUri(
      vscode.Uri.joinPath(this.extensionUri, 'node_modules', '@fullcalendar', 'list', 'index.global.min.js')
    );

    this.panel.webview.html = this.buildHtml(webview, {
      logoUri,
      coreJsUri,
      dayGridJsUri,
      timeGridJsUri,
      listJsUri,
    });
  }

  refresh(): void {
    void this.panel?.webview.postMessage({ type: 'loadEvents', captureUrl: CAPTURE_URL });
  }

  private buildHtml(
    webview: vscode.Webview,
    assets: {
      logoUri: vscode.Uri;
      coreJsUri: vscode.Uri;
      dayGridJsUri: vscode.Uri;
      timeGridJsUri: vscode.Uri;
      listJsUri: vscode.Uri;
    }
  ): string {
    const csp = [
      `default-src 'none'`,
      `script-src ${webview.cspSource} 'unsafe-inline' 'unsafe-eval'`,
      `style-src ${webview.cspSource} 'unsafe-inline'`,
      `font-src ${webview.cspSource} data:`,
      `img-src ${webview.cspSource} https: data:`,
      `connect-src http://127.0.0.1:8765`,
    ].join('; ');

    return `<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <meta http-equiv="Content-Security-Policy" content="${csp}">
  <script src="${assets.coreJsUri}"><\/script>
  <script src="${assets.dayGridJsUri}"><\/script>
  <script src="${assets.timeGridJsUri}"><\/script>
  <script src="${assets.listJsUri}"><\/script>
  <style>
    :root {
      --fc-page-bg-color: #1e1e1e;
      --fc-neutral-bg-color: rgba(255, 255, 255, 0.04);
      --fc-border-color: #3e3e42;
      --fc-neutral-text-color: #a6a6a6;
      --fc-button-bg-color: #0e639c;
      --fc-button-border-color: #0e639c;
      --fc-button-hover-bg-color: #1177bb;
      --fc-button-hover-border-color: #1177bb;
      --fc-button-active-bg-color: #094771;
      --fc-button-active-border-color: #094771;
      --fc-button-text-color: #ffffff;
      --fc-event-bg-color: #0e639c;
      --fc-event-border-color: #0e639c;
      --fc-event-text-color: #ffffff;
      --fc-today-bg-color: rgba(14, 99, 156, 0.12);
    }
    *, *::before, *::after { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      height: 100%;
      overflow: hidden;
      background: #1e1e1e;
      color: #d4d4d4;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }
    body { display: flex; flex-direction: column; }
    .header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 8px 14px;
      background: #252526;
      border-bottom: 1px solid #3e3e42;
      flex-shrink: 0;
    }
    .header-left { display: flex; align-items: center; gap: 10px; }
    .logo { height: 32px; }
    .header-title { font-size: 0.9em; color: #888; }
    .toolbar { display: flex; align-items: center; gap: 8px; }
    .status { font-size: 0.82em; color: #a6a6a6; }
    .panel { flex: 1; min-height: 0; overflow: hidden; padding: 10px; }
    #calendar-shell, #calendar { height: 100%; }
    .loading-screen {
      height: 100%;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 12px;
      color: #888;
      font-size: 0.9em;
    }
    .spinner {
      width: 32px;
      height: 32px;
      border: 3px solid #3e3e42;
      border-top-color: #007acc;
      border-radius: 50%;
      animation: spin 0.8s linear infinite;
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    .error-screen {
      height: 100%;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 10px;
      padding: 40px;
      text-align: center;
      color: #f48771;
    }
    .error-screen h3 { margin: 0; font-size: 1em; }
    .error-screen pre {
      background: #2d2d2d;
      padding: 10px;
      border-radius: 4px;
      font-size: 0.78em;
      color: #ccc;
      white-space: pre-wrap;
      max-width: 500px;
      text-align: left;
    }
    .btn {
      padding: 8px 16px;
      border: none;
      border-radius: 4px;
      cursor: pointer;
      font-size: 0.9em;
      font-family: inherit;
      background: #007acc;
      color: #fff;
    }
    .btn:hover { background: #005f9e; }
    .fc { height: 100%; }
    .fc .fc-toolbar-title { font-size: 1.1em; color: #d4d4d4; }
    .fc .fc-button { box-shadow: none; }
    .fc .fc-list-event:hover td, .fc .fc-daygrid-day:hover { background: rgba(255, 255, 255, 0.02); }
    .fc-theme-standard td, .fc-theme-standard th { border-color: #3e3e42; }
    .fc .fc-col-header-cell-cushion,
    .fc .fc-daygrid-day-number,
    .fc .fc-list-day-text,
    .fc .fc-list-day-side-text {
      color: #d4d4d4;
      text-decoration: none;
    }
    .fc .fc-list-event-title a, .fc .fc-event-title, .fc .fc-event-time { color: #ffffff; }
    .fc .fc-timegrid-axis-cushion, .fc .fc-timegrid-slot-label-cushion { color: #a6a6a6; }
  </style>
</head>
<body>
  <div class="header">
    <div class="header-left">
      <img class="logo" src="${assets.logoUri}" alt="CHA_OS">
      <span class="header-title">Chronos</span>
    </div>
    <div class="toolbar">
      <span class="status" id="status">Preparing calendar...</span>
      <button class="btn" id="refresh-btn" type="button">Refresh</button>
    </div>
  </div>

  <div class="panel">
    <div class="loading-screen" id="loading">
      <div class="spinner"></div>
      <span>Loading calendar...</span>
    </div>
    <div class="error-screen" id="error-screen" style="display:none">
      <h3>Could not load calendar</h3>
      <pre id="error-detail"></pre>
      <button class="btn" onclick="location.reload()">Retry</button>
    </div>
    <div id="calendar-shell" style="display:none">
      <div id="calendar"></div>
    </div>
  </div>

  <script>
    var vscode = acquireVsCodeApi();
    var calendar = null;
    var captureUrl = '${CAPTURE_URL}';

    function $(id) { return document.getElementById(id); }
    function setStatus(text) {
      var statusEl = $('status');
      if (statusEl) {
        statusEl.textContent = text;
      }
    }

    function showError(msg) {
      var loading = $('loading');
      if (loading) { loading.style.display = 'none'; }
      var shell = $('calendar-shell');
      if (shell) { shell.style.display = 'none'; }
      var errorScreen = $('error-screen');
      if (errorScreen) { errorScreen.style.display = ''; }
      var detail = $('error-detail');
      if (detail) { detail.textContent = msg; }
      setStatus('Calendar unavailable');
    }

    function getRangeInfo() {
      var now = new Date();
      return {
        start: new Date(now.getFullYear(), now.getMonth() - 1, 1),
        end: new Date(now.getFullYear(), now.getMonth() + 2, 1),
      };
    }

    function mapEvent(event) {
      return {
        id: event.id,
        title: event.title,
        start: event.start,
        end: event.end,
        allDay: event.allDay,
        extendedProps: {
          location: event.location,
          description: event.description,
          source: event.source
        }
      };
    }

    function buildTooltip(info) {
      var parts = [];
      if (info.event.extendedProps.location) { parts.push(info.event.extendedProps.location); }
      if (info.event.extendedProps.description) { parts.push(info.event.extendedProps.description); }
      if (info.event.extendedProps.source) { parts.push('Source: ' + info.event.extendedProps.source); }
      return parts.join('\\n');
    }

    function fetchEvents() {
      var range = getRangeInfo();
      var url = captureUrl + '/api/calendar/work/events'
        + '?start=' + encodeURIComponent(range.start.toISOString())
        + '&end=' + encodeURIComponent(range.end.toISOString());

      setStatus('Refreshing events...');

      return fetch(url)
        .then(function(response) {
          if (!response.ok) {
            throw new Error('HTTP ' + response.status);
          }
          return response.json();
        })
        .then(function(data) {
          if (calendar) {
            calendar.removeAllEvents();
            calendar.addEventSource(data.map(mapEvent));
          }
          setStatus('Synced ' + data.length + ' events');
        });
    }

    function ensureCalendar(url) {
      captureUrl = url || captureUrl;

      if (typeof FullCalendar === 'undefined' || !FullCalendar.Calendar) {
        showError('FullCalendar library failed to load.');
        return;
      }

      var loading = $('loading');
      if (loading) { loading.style.display = 'none'; }
      var shell = $('calendar-shell');
      if (shell) { shell.style.display = 'block'; }
      var errorScreen = $('error-screen');
      if (errorScreen) { errorScreen.style.display = 'none'; }

      if (!calendar) {
        var el = $('calendar');
        if (!el) {
          showError('Calendar element not found.');
          return;
        }

        calendar = new FullCalendar.Calendar(el, {
          initialView: 'timeGridWeek',
          headerToolbar: {
            left: 'prev,next today',
            center: 'title',
            right: 'dayGridMonth,timeGridWeek,timeGridDay,listWeek'
          },
          height: '100%',
          nowIndicator: true,
          editable: false,
          selectable: false,
          allDaySlot: true,
          firstDay: 1,
          eventDidMount: function(info) {
            var tooltip = buildTooltip(info);
            if (tooltip) {
              info.el.title = tooltip;
            }
          },
          eventClick: function(info) {
            var tooltip = buildTooltip(info);
            if (tooltip) {
              setStatus(tooltip.replace(/\\n/g, ' | '));
            }
          }
        });
        calendar.render();
      }

      fetchEvents().catch(function(err) {
        showError('Calendar fetch failed: ' + err.message);
      });
    }

    window.addEventListener('message', function(event) {
      var msg = event.data;
      if (msg.type === 'loadEvents') {
        ensureCalendar(msg.captureUrl);
      }
    });

    document.getElementById('refresh-btn').addEventListener('click', function() {
      vscode.postMessage({ type: 'refresh' });
    });

    function waitForCalendar() {
      if (typeof FullCalendar === 'undefined' || !FullCalendar.Calendar) {
        setTimeout(waitForCalendar, 200);
        return;
      }
      vscode.postMessage({ type: 'ready' });
    }

    setTimeout(waitForCalendar, 50);
  <\/script>
</body>
</html>`;
  }
}
