"""Preview exactly what will be written. No upload or automatic clipboard access."""
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QIODevice,QSaveFile,QStandardPaths
from PySide6.QtWidgets import (QApplication,QDialog,QFileDialog,QHBoxLayout,
                               QMessageBox,QPlainTextEdit,QVBoxLayout)
from app_widgets import button,label


def save_text(path,text):
    target=QSaveFile(str(path))
    if not target.open(QIODevice.WriteOnly):
        raise OSError(target.errorString())
    data=text.replace('\n','\r\n').encode('utf-8-sig')
    if target.write(data)!=len(data):
        target.cancelWriting()
        raise OSError('写入未完成')
    if not target.commit():
        raise OSError(target.errorString())


class ReportDialog(QDialog):
    def __init__(self,parent,collect):
        super().__init__(parent)
        self.collect=collect
        self.setWindowTitle('VK03 Studio · 导出诊断报告')
        self.resize(700,600)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,18)
        layout.setSpacing(12)
        title=label('诊断报告预览')
        title.setObjectName('heading')
        layout.addWidget(title)
        layout.addWidget(label('仅在本机生成。已排除原始日志、序列号、个人路径和凭据。分享前请检查以下内容。',True))
        self.preview=QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setStyleSheet('QPlainTextEdit {background:#101720; color:#dfebf5; border:1px solid #354354; border-radius:8px; padding:10px}')
        layout.addWidget(self.preview,1)
        self.note=label('',True)
        layout.addWidget(self.note)
        row=QHBoxLayout()
        layout.addLayout(row)
        row.addWidget(button('刷新预览',self.refresh))
        row.addStretch()
        row.addWidget(button('关闭',self.reject))
        row.addWidget(button('复制报告',self.copy_report))
        self.save_button=button('保存为 TXT',self.save_report,True)
        self.save_button.setDefault(True)
        row.addWidget(self.save_button)
        self.refresh()

    def refresh(self):
        self.preview.setPlainText(self.collect())
        self.note.setText('刷新只更新已有数据，不会重新连接设备。')

    def copy_report(self):
        QApplication.clipboard().setText(self.preview.toPlainText())
        self.note.setText('已复制预览内容。')

    def save_report(self):
        name=datetime.now().strftime('VK03-Studio-Report-%Y%m%d-%H%M%S.txt')
        folder=Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))
        path,_=QFileDialog.getSaveFileName(self,'保存诊断报告',str(folder/name),'文本文件 (*.txt)')
        if not path:
            return
        target=Path(path)
        if target.suffix.lower()!='.txt':
            target=Path(path+'.txt')
            # The native dialog did not confirm overwrite for the appended suffix.
            if target.exists() and QMessageBox.question(self,'确认替换','同名 TXT 文件已存在，是否替换？')!=QMessageBox.Yes:
                return
        try:
            save_text(target,self.preview.toPlainText())
        except OSError:
            self.note.setText('保存失败，请检查文件是否被占用或选择其他可写目录。')
            return
        self.note.setText('已保存到本机  ·  '+target.name)

