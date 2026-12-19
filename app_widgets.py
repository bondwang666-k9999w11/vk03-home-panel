from PySide6.QtWidgets import QLabel, QPushButton
def button(text,callback=None,primary=False):
    b=QPushButton(text)
    if callback:b.clicked.connect(callback)
    if primary:b.setObjectName('primary')
    return b

def label(text,muted=False):
    from PySide6.QtCore import Qt
    l=QLabel(text);l.setTextFormat(Qt.PlainText);l.setWordWrap(True)
    if muted:l.setObjectName('muted')
    return l

