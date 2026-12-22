/* Loaded into an off-the-record, local-only page in the main window. */
new QWebChannel(qt.webChannelTransport, ({objects: {pty}}) => {
    const terminal = new Terminal({
        allowTransparency: true,
        fontFamily: '"Cascadia Mono", Consolas, monospace',
        fontSize: 15,
        cursorBlink: true,
        scrollback: 5000,
        theme: {background: '#00000000', foreground: '#e3edf9', cursor: '#79e6da'},
        linkHandler: {activate() {}},
    });
    const fit = new FitAddon.FitAddon();
    terminal.loadAddon(fit);
    terminal.open(document.getElementById('terminal'));
    terminal.onData(data => pty.input(data));
    terminal.onResize(({cols, rows}) => pty.resize(cols, rows));
    terminal.attachCustomKeyEventHandler(e => {
        if (!e.ctrlKey || !e.shiftKey || e.altKey || e.metaKey) return true;
        const key = e.code === 'Space' ? ' ' : e.code.replace(/^(Key|Digit)/, '').toLowerCase();
        if (key.length !== 1 || !pty.shortcuts.includes(key)) return true;
        e.preventDefault();
        if (e.type === 'keydown' && !e.repeat) pty.shortcut(key);
        return false;
    });
    pty.output.connect(text => terminal.write(text, () => pty.consumed()));
    new ResizeObserver(() => fit.fit()).observe(document.body);
    fit.fit();
    terminal.focus();
    pty.start(terminal.cols, terminal.rows);
});
