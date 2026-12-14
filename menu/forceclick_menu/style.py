"""Popup look (libadwaita colours, so it follows the dark/light theme)."""

CSS = b"""
/* Not fully transparent: a fully transparent surface gets no pointer
   events, so the pointer position would never arrive. 1% is invisible. */
window.forceclick { background: alpha(black, 0.01); }
.card-popup {
    background: @window_bg_color;
    border-radius: 14px;
    border: 1px solid alpha(@borders, 0.6);
    padding: 6px;
    box-shadow: 0 6px 18px alpha(black, 0.35);
}
/* Same colour as the card background: draw_arrow fills with it. */
.popup-arrow { color: @window_bg_color; }
.card-popup.lookup { padding: 10px 6px 8px 6px; }
.lookup-page { padding: 4px 16px 8px 16px; }
.lookup-heading { margin-top: 6px; }
.lookup-sense { margin-left: 14px; line-height: 1.25; }
.lookup-section { opacity: 0.85; }
.lookup-result { margin: 4px 0 8px 0; }
.lookup-more { font-size: 0.9em; margin-top: 6px; }
.lookup-tabs {
    background: alpha(currentColor, 0.07);
    border-radius: 9px;
    padding: 3px;
}
.lookup-tabs button {
    background: none;
    box-shadow: none;
    border-radius: 6px;
    min-height: 0;
    padding: 3px 12px;
    font-size: 0.85em;
    font-weight: normal;
}
.lookup-tabs button:hover { background: alpha(currentColor, 0.07); }
.lookup-tabs button:checked { background: alpha(currentColor, 0.18); }
.popup-title {
    font-weight: 600;
    padding: 6px 10px 0 10px;
}
.popup-subtitle {
    font-size: 0.85em;
    opacity: 0.6;
    padding: 0 10px 6px 10px;
}
list.entries { background: transparent; }
list.entries row {
    border-radius: 8px;
    padding: 7px 10px;
    min-height: 0;
}
list.entries row:hover { background: alpha(currentColor, 0.07); }
list.entries row:selected,
list.entries row:selected:hover {
    background: @accent_bg_color;
    color: @accent_fg_color;
}
.key-hint {
    font-family: monospace;
    font-size: 0.85em;
    padding: 1px 7px;
    border-radius: 6px;
    background: alpha(currentColor, 0.1);
    opacity: 0.8;
}
"""
