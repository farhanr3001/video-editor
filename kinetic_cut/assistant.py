"""MCP connection/status panel. Deliberately NOT an embedded AI chatbot."""
from .theme_widgets import set_ui_style
import json
import os
import secrets
import threading
import time
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Slot, Qt, QTimer
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QLabel,
    QPushButton,QPlainTextEdit,QCheckBox,QMessageBox,QGridLayout)
from .assistant_api import EditorAPI, TOOLS
from .assistant_server import MCPServer


def connection_file():
    from .config import CONFIG_DIR
    return CONFIG_DIR/'assistant-connection.json'


def connection_settings():
    path=connection_file()
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data.get('token'),str) and len(data['token'])>=32:return data
    except (OSError,ValueError,TypeError):pass
    return dict(token=secrets.token_urlsafe(32),port=48765)


def port_reserved(error):
    """True for WSAEACCES: Windows holds the port in an excluded range; nothing is listening."""
    import errno
    return getattr(error,'winerror',None)==10013 or getattr(error,'errno',None)==errno.EACCES


def codex_snippet(url,token):
    return ('[mcp_servers.kinetic_cut]\nurl = '+json.dumps(url)+'\n'
            'http_headers = { Authorization = '+json.dumps('Bearer '+token)+' }\n'
            'startup_timeout_sec = 10\ntool_timeout_sec = 30\n')


def register_codex(url,token,path=None):
    """Preserve all unrelated configuration; backup before this one-server update."""
    import re
    path=Path(path) if path else Path(os.environ.get('CODEX_HOME',str(Path.home()/'.codex')))/'config.toml'
    path.parent.mkdir(parents=True,exist_ok=True)
    original=path.read_text(encoding='utf-8') if path.exists() else ''
    # Do not replace a similarly named plugin/table. Our generated table is flat.
    pattern=r'(?ms)^\[mcp_servers\.kinetic_cut\]\s*\n.*?(?=^\[|\Z)'
    if re.search(r'^\[mcp_servers\.kinetic_cut\.',original,re.M):
        raise ValueError('Existing nested Kinetic Cut configuration: use Copy MCP configuration and update it manually.')
    snippet=codex_snippet(url,token)
    updated=re.sub(pattern,lambda _:snippet+'\n',original,count=1) if re.search(pattern,original) else original.rstrip()+'\n\n'+snippet
    if updated==original:return str(path)
    if path.exists():
        backup=path.with_name('config.before-kinetic-cut-'+time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)+'.toml')
        backup.write_text(original,encoding='utf-8')
    pending=path.with_name(path.name+'.kinetic-cut.tmp'); pending.write_text(updated,encoding='utf-8'); pending.replace(path)
    return str(path)


def antigravity_config(command=None, args=None, cwd=None):
    import sys
    if command is None:
        if getattr(sys, 'frozen', False):
            command = str(Path(sys.executable).resolve())
            args = ['--mcp-bridge']
            cwd = None
        else:
            project_dir = Path(__file__).resolve().parent.parent
            venv_py = project_dir / '.venv' / 'Scripts' / 'python.exe'
            command = str(venv_py.resolve()) if venv_py.exists() else str(Path(sys.executable).resolve())
            args = ['-m', 'kinetic_cut.mcp_bridge']
            cwd = str(project_dir)
    entry = {'command': command, 'args': args or []}
    if cwd:
        entry['cwd'] = cwd
    return entry


def antigravity_snippet(command=None, args=None, cwd=None):
    return json.dumps({'mcpServers': {'kinetic-cut': antigravity_config(command, args, cwd)}}, indent=2)


def register_antigravity(path=None, command=None, args=None, cwd=None):
    """Safely register Kinetic Cut in Antigravity mcp_config.json, preserving other servers."""
    targets = [Path(path)] if path else [
        Path.home() / '.gemini' / 'config' / 'mcp_config.json',
        Path.home() / '.gemini' / 'antigravity-ide' / 'mcp_config.json',
        Path(__file__).resolve().parent.parent / '.agents' / 'mcp_config.json',
    ]
    entry = antigravity_config(command, args, cwd)
    updated_paths = []
    for target in targets:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            original = target.read_text(encoding='utf-8') if target.exists() else ''
            try:
                data = json.loads(original) if original.strip() else {}
            except Exception:
                data = {}
            if not isinstance(data, dict):
                data = {}
            servers = data.setdefault('mcpServers', {})
            servers['kinetic-cut'] = entry
            content = json.dumps(data, indent=2) + '\n'
            if content != original:
                if target.exists() and original.strip():
                    backup = target.with_name('mcp_config.before-kinetic-cut-' + time.strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(3) + '.json')
                    backup.write_text(original, encoding='utf-8')
                pending = target.with_name(target.name + '.kinetic-cut.tmp')
                pending.write_text(content, encoding='utf-8')
                pending.replace(target)
            updated_paths.append(str(target))
        except Exception:
            pass
    return updated_paths[0] if updated_paths else str(targets[0])


def claude_config(command=None, args=None):
    """Claude's local stdio entry; no shell, Node install or copied access token."""
    entry = antigravity_config(command, args)
    if 'cwd' in entry:
        entry['args'] = [str(Path(__file__).resolve().parent.parent/'main.py'), '--mcp-bridge']
        entry.pop('cwd')
    return entry


def claude_snippet(command=None, args=None):
    return json.dumps({'mcpServers': {'kinetic-cut': claude_config(command, args)}}, indent=2)


def claude_code_command(command=None, args=None):
    # PowerShell single-quoted JSON preserves Windows paths and embedded quotes.
    entry = dict(type='stdio', **claude_config(command, args))
    return "claude mcp add-json --scope user kinetic-cut '"+json.dumps(entry).replace("'", "''")+"'"


def register_claude(path=None, command=None, args=None):
    """Merge Claude Desktop configuration; reject malformed files without changes."""
    target = Path(path) if path else Path(os.environ.get('APPDATA', str(Path.home()/'AppData/Roaming')))/'Claude/claude_desktop_config.json'
    original = target.read_text(encoding='utf-8-sig') if target.exists() else ''
    data = json.loads(original) if original.strip() else {}
    if not isinstance(data, dict) or not isinstance(data.get('mcpServers', {}), dict):
        raise ValueError('Invalid Claude configuration. Fix its JSON before connecting Kinetic Cut.')
    entry = claude_config(command, args)
    servers = data.setdefault('mcpServers', {})
    if servers.get('kinetic-cut') == entry:return str(target)
    servers['kinetic-cut'] = entry
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        backup = target.with_name(target.stem+'.before-kinetic-cut-'+time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)+'.json')
        backup.write_bytes(target.read_bytes())
    pending = target.with_name(target.name+'.kinetic-cut.tmp')
    pending.write_text(json.dumps(data, indent=2)+'\n', encoding='utf-8'); pending.replace(target)
    return str(target)


class AssistantConnection(QObject):
    requested=Signal(object)
    changed=Signal()
    def __init__(self,window):
        super().__init__(window); self.w=window; self.api=EditorAPI(window); self.server=None
        self.config=connection_settings(); self.client=''; self.last_seen=0.; self.activity=[]; self.pending=[]; self.lock=threading.Lock()
        self.requested.connect(self.execute,Qt.QueuedConnection); self.dialog=None; self.error=''
        self.badge_timer=QTimer(self); self.badge_timer.timeout.connect(self.refresh_button); self.badge_timer.start(5000)
        if window.settings.get('assistant_enabled',False):self.start()
    def note(self,message):
        self.activity.append(time.strftime('%H:%M:%S')+'  '+message); self.activity=self.activity[-100:]; self.changed.emit()
    @property
    def verified(self):return bool(self.server and self.client and self.last_seen and not self.error)
    def status_text(self):
        if self.error:return self.error
        if not self.server:return 'Connection disabled'
        if not self.verified:return 'Ready · Waiting for an MCP client to connect'
        age=max(0,int(time.time()-self.last_seen))
        return f'Client verified: {self.client} · Last request {age}s ago'+(' · Idle' if age>60 else '')
    def refresh_button(self):
        from .icons import lucide_icon
        button=getattr(self.w,'assistant_button',None)
        if button is None:return
        button.setIcon(lucide_icon('connection-check' if self.verified else 'sparkles','#58cf87' if self.verified else '#d8dae0',18))
        button.setProperty('clientVerified',self.verified)
        button.setToolTip('MCP connection setup/status — no built-in chatbot\n'+self.status_text())
        button.setAccessibleDescription(self.status_text())
    def start(self):
        if self.server:return
        saved=int(self.config.get('port',48765)); moved=False
        try:
            try:self.server=MCPServer(self.dispatch,TOOLS,self.config['token'],saved)
            except OSError as error:
                # Windows (Hyper-V/WSL networking) reserves blocks of ports from 49152 up and
                # refuses them with WSAEACCES. Nothing is listening there, so move to a free
                # port instead of failing. A port in use by another program is NOT moved:
                # that may be a second Kinetic Cut, and the owner must see it.
                if not port_reserved(error):raise
                self.server=self.fallback_server(saved); moved=True
            self.config['port']=self.server.port
            connection_file().write_text(json.dumps(self.config,indent=2),encoding='utf-8')
            self.error=''
            if moved:self.note(f'Windows has reserved port {saved}, so the connection moved to port {self.server.port}. '
                               'Claude Desktop, Claude Code and Antigravity follow automatically. '
                               'An assistant set up with the address itself (Codex) must be connected again.')
            self.note('Local MCP connection enabled. Waiting for an assistant.')
        except OSError as error:
            if self.server:self.server.close(); self.server=None
            reason=('Windows has reserved its port and no other port could be opened. '
                    if port_reserved(error) else 'Another program, possibly a second Kinetic Cut, is using its port. ')
            self.error='Could not start MCP. '+reason+str(error); self.note(self.error)
    def fallback_server(self,saved):
        last=None
        for port in [*range(48765,48775),0]:
            if port==saved:continue
            try:return MCPServer(self.dispatch,TOOLS,self.config['token'],port)
            except OSError as error:last=error
        raise last
    def stop(self):
        with self.lock:
            for request in self.pending:
                request['cancelled']=True; request['error']='MCP connection stopped'; request['event'].set()
        if self.server:self.server.close(); self.server=None
        self.client=''; self.last_seen=0.; self.note('MCP connection stopped.')
    def dispatch(self,name,args):
        if name=='apply_edits':return self.apply_edits(args)
        return self.ask(name,args)
    def apply_edits(self,args):
        """Work out a batch on this connection's thread, so the window stays usable meanwhile."""
        from .assistant_api import GUI_OPS,coerce_numbers
        args=coerce_numbers('apply_edits',args); operations=args.get('operations')
        if set(args)-{'revision','operations','timeline_id'} or not {'revision','operations'}<=set(args):return self.ask('apply_edits',args)
        if isinstance(operations,list) and any(isinstance(op,dict) and op.get('op') in GUI_OPS for op in operations):return self.ask('apply_edits',args)
        task=self.ask('_begin_edits',args)
        return self.ask('_finish_edits',dict(task=self.api.prepare_edits(task)))
    def ask(self,name,args):
        request=dict(name=name,args=args,event=threading.Event(),deadline=time.monotonic()+8,cancelled=False,started=False)
        with self.lock:self.pending.append(request)
        self.requested.emit(request)
        if not request['event'].wait(10):
            with self.lock:
                started=request['started']
                if not started:
                    request['cancelled']=True
                    if request in self.pending:self.pending.remove(request)
            # Work that has begun will land: wait for its real answer instead of reporting a failure.
            if not started:raise TimeoutError('Editor is busy. Nothing was changed; try again in a moment.')
            if not request['event'].wait(100):raise TimeoutError('The editor is still working on this request. Inspect state before retrying.')
        if request.get('error'):raise ValueError(request['error'])
        return request.get('result')
    @Slot(object)
    def execute(self,request):
        try:
            with self.lock:
                if request['cancelled'] or time.monotonic()>request['deadline']:raise TimeoutError('Editor is busy. Nothing was changed; try again in a moment.')
                request['started']=True
            self.last_seen=time.time()
            if request['name']=='_connected':
                self.client=str(request['args']['client'])[:100]; self.note('Handshake received from '+self.client); request['result']={}
            else:
                # Stateless clients can reuse their tool list after the editor
                # restarts. A valid authenticated request also verifies access.
                if not self.client:self.client='MCP client'
                name,args=request['name'],request['args']
                if name=='_finish_edits':request['result']=self.api.finish_edits(**args)
                else:
                    self.note(name.replace('_begin_edits','apply_edits'))
                    request['result']={} if name=='_activity' else self.api.begin_edits(**args) if name=='_begin_edits' else self.api.dispatch(name,args)
        except Exception as error:
            request['error']=str(error); self.note('Request failed: '+str(error)[:250])
        finally:
            with self.lock:
                if request in self.pending:self.pending.remove(request)
            request['event'].set()
    def show(self):
        if self.dialog is None:self.dialog=ConnectionDialog(self)
        self.dialog.show(); self.dialog.raise_(); self.dialog.activateWindow()


def configure_startup_connection(window,arguments):
    """Command-line setup may enable/configure MCP, but never opens its panel."""
    if not {'--enable-mcp','--connect-codex','--connect-antigravity','--connect-claude'}.intersection(arguments):return
    from .config import save_settings
    connection=window.assistant_connection; connection.start()
    if connection.server:
        window.settings['assistant_enabled']=True; save_settings(window.settings)
        if '--connect-codex' in arguments:
            register_codex(connection.server.url,connection.config['token'])
            connection.note('Codex configured. Reload MCP servers / restart Codex to load tools.')
        if '--connect-antigravity' in arguments:
            path=register_antigravity()
            connection.note('Antigravity configured ('+path+'). Reload MCP servers / restart Antigravity to load tools.')
        if '--connect-claude' in arguments:
            path=register_claude()
            connection.note('Claude Desktop configured ('+path+'). Fully quit and restart Claude to load tools.')


class ConnectionDialog(QDialog):
    def __init__(self,connection):
        super().__init__(connection.w); self.c=connection; self.setWindowTitle('AI Assistant — MCP Connection'); self.resize(640,540)
        root=QVBoxLayout(self)
        title=QLabel('Connect your AI assistant to Kinetic Cut'); set_ui_style(title, 'font-size:17px;font-weight:600'); root.addWidget(title)
        intro=QLabel('Keep Kinetic Cut open and give editing instructions in Claude Desktop, Claude Code, Antigravity, Codex, or another MCP-compatible assistant.'); intro.setWordWrap(True); root.addWidget(intro)
        status_row=QHBoxLayout(); self.status_icon=QLabel(); status_row.addWidget(self.status_icon)
        self.status=QLabel(); self.status.setWordWrap(True); status_row.addWidget(self.status,1); root.addLayout(status_row)
        self.address=QLabel(); self.address.setTextInteractionFlags(Qt.TextSelectableByMouse); root.addWidget(self.address)
        
        row=QGridLayout(); self.toggle=QPushButton(); self.toggle.clicked.connect(self.toggle_connection); row.addWidget(self.toggle,0,0)
        install_ag=QPushButton('Connect to Antigravity'); install_ag.clicked.connect(self.install_antigravity); row.addWidget(install_ag,0,1)
        install=QPushButton('Connect to Codex'); install.clicked.connect(self.install); row.addWidget(install,1,0)
        install_claude=QPushButton('Connect to Claude Desktop'); install_claude.clicked.connect(self.install_claude); row.addWidget(install_claude,1,1)
        root.addLayout(row)

        copy_row=QGridLayout()
        copy_ag=QPushButton('Copy Antigravity JSON'); copy_ag.clicked.connect(self.copy_antigravity); copy_row.addWidget(copy_ag,0,0)
        copy_button=QPushButton('Copy Codex TOML'); copy_button.clicked.connect(self.copy_config); copy_row.addWidget(copy_button,0,1)
        copy_claude=QPushButton('Copy Claude Desktop JSON'); copy_claude.clicked.connect(self.copy_claude); copy_row.addWidget(copy_claude,1,0)
        copy_code=QPushButton('Copy Claude Code command'); copy_code.clicked.connect(self.copy_claude_code); copy_row.addWidget(copy_code,1,1)
        root.addLayout(copy_row)

        self.auto=QCheckBox('Enable this connection whenever Kinetic Cut opens'); self.auto.setChecked(connection.w.settings.get('assistant_enabled',False)); self.auto.toggled.connect(self.automatic); root.addWidget(self.auto)
        guide=QLabel('1. Enable the connection above.\n2. Connect your desktop assistant, or copy its configuration. For Claude Code, paste the copied command into PowerShell, then check /mcp.\n3. Fully quit and restart Claude Desktop, or reload your other client, then ask it to inspect Kinetic Cut.\n\nStatus becomes verified after a real handshake or tool request.'); guide.setWordWrap(True); root.addWidget(guide)
        privacy=QLabel('Local access only. Tools can edit the project and use editor controls; timeline edits are undoable. Preview images and project information requested by your assistant are shared with that assistant.'); privacy.setWordWrap(True); root.addWidget(privacy)
        self.log=QPlainTextEdit(); self.log.setReadOnly(True); root.addWidget(self.log,1)
        close=QPushButton('Close'); close.clicked.connect(self.close); root.addWidget(close,0,Qt.AlignRight)
        connection.changed.connect(self.refresh); self.timer=QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(1000); self.refresh()
    def refresh(self):
        c=self.c
        from .icons import lucide_icon
        self.status_icon.setPixmap(lucide_icon('connection-check','#58cf87',22).pixmap(22,22)); self.status_icon.setVisible(c.verified)
        self.status.setText(c.status_text()); set_ui_style(self.status, 'color:@success' if c.verified else '')
        c.refresh_button(); self.address.setText(c.server.url if c.server else f"http://127.0.0.1:{c.config['port']}/mcp")
        self.toggle.setText('Disconnect' if c.server else 'Enable connection')
        content='\n'.join(c.activity)
        if self.log.toPlainText()!=content:self.log.setPlainText(content); self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
    def toggle_connection(self):self.c.stop() if self.c.server else self.c.start()
    def automatic(self,enabled):
        from .config import save_settings
        self.c.w.settings['assistant_enabled']=enabled; save_settings(self.c.w.settings)
    def install_antigravity(self):
        self.c.start()
        if not self.c.server:return
        try:
            path=register_antigravity(); self.auto.setChecked(True)
            self.c.note('Antigravity configuration saved. Reload MCP servers or restart Antigravity to load tools.')
            QMessageBox.information(self,'MCP configured','Kinetic Cut was added to Antigravity!\n\nConfiguration written to:\n'+path+'\n\nTo use it:\n1. Reload MCP servers or restart Antigravity IDE.\n2. Ask the agent in Antigravity to inspect or edit your Kinetic Cut project!')
        except Exception as error:QMessageBox.warning(self,'Connection setup',str(error))
    def install(self):
        self.c.start()
        if not self.c.server:return
        try:
            path=register_codex(self.c.server.url,self.c.config['token']); self.auto.setChecked(True)
            self.c.note('Codex configuration saved. Reload MCP servers or restart Codex to load the tools.')
            QMessageBox.information(self,'MCP configured','Kinetic Cut was added to Codex.\n\nReload MCP servers or restart Codex, then ask it to inspect Kinetic Cut.\n\nConfiguration: '+path)
        except Exception as error:QMessageBox.warning(self,'Connection setup',str(error))
    def install_claude(self):
        self.c.start()
        if not self.c.server:return
        try:
            path=register_claude(); self.auto.setChecked(True)
            self.c.note('Claude Desktop configuration saved. Fully quit and restart Claude Desktop to load tools.')
            QMessageBox.information(self,'MCP configured','Kinetic Cut was added to Claude Desktop.\n\nFully quit Claude Desktop (including its tray icon) and reopen it, then enable Kinetic Cut in your chat tools. Keep the editor open.\n\nConfiguration: '+path)
        except Exception as error:QMessageBox.warning(self,'Connection setup',str(error))
    def copy_claude(self):
        self.c.start()
        if self.c.server:
            QApplication.clipboard().setText(claude_snippet()); self.c.note('Claude Desktop MCP configuration copied.')
    def copy_claude_code(self):
        self.c.start()
        if self.c.server:
            QApplication.clipboard().setText(claude_code_command()); self.auto.setChecked(True)
            self.c.note('Claude Code command copied. Paste into PowerShell, then use /mcp in Claude Code.')
    def copy_antigravity(self):
        self.c.start()
        QApplication.clipboard().setText(antigravity_snippet())
        self.c.note('Antigravity MCP configuration copied to clipboard.')
    def copy_config(self):
        self.c.start()
        if self.c.server:
            QApplication.clipboard().setText(codex_snippet(self.c.server.url,self.c.config['token'])); self.c.note('MCP configuration copied. Treat the local access token as private.')
