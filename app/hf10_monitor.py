"""Read-only local monitor; output deltas only, never reasoning or secrets in exports."""
from datetime import datetime,timezone
import json
from queue import Queue,Empty
from threading import Thread
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog,QWidget,QVBoxLayout,QLabel,QPlainTextEdit,QTabWidget,QPushButton
from . import managed_common as m

class MonitorPane(QWidget):
    def __init__(self,studio,jid=None,parent=None):
        super().__init__(parent);self.st=studio;self.jid=jid;self.busy=False;self.snapshot=None;self.results=Queue(maxsize=1);self.last_values={};self.generation=0
        v=QVBoxLayout(self);self.status=QLabel('Đang đọc Job...');self.status.setWordWrap(True);v.addWidget(self.status)
        self.clock=QLabel('');v.addWidget(self.clock)
        self.tabs=QTabWidget();v.addWidget(self.tabs,1)
        self.summary=QPlainTextEdit();self.output=QPlainTextEdit();self.prompt=QPlainTextEdit();self.events=QPlainTextEdit()
        self.status.setObjectName('workspaceTitle');self.clock.setStyleSheet('font-size:16px;font-weight:600;padding:8px;')
        for w,label in ((self.summary,'Nội dung dễ đọc'),(self.output,'JSON gốc'),(self.prompt,'Prompt thực tế'),(self.events,'Sự kiện / token')):
            w.setReadOnly(True);self.tabs.addTab(w,label)
        v.addWidget(QLabel('Chỉ nội dung phản hồi công khai; không có suy luận nội bộ. Đang chạy: tối đa 200.000 ký tự mới nhất; hoàn tất: phản hồi đã lưu; lỗi: phần đã nhận (nếu có), không phải bản nhập phim.'))
        self.timer=QTimer(self);self.timer.setInterval(4500);self.timer.timeout.connect(self.refresh);self.timer.start()
        self.clock_timer=QTimer(self);self.clock_timer.setInterval(1000);self.clock_timer.timeout.connect(self.update_clock);self.clock_timer.start();self.refresh()
    def set_job(self,jid):
        if jid==self.jid:return
        self.generation+=1;self.jid=jid;self.snapshot=None;self.last_values={}
        for widget in (self.summary,self.output,self.prompt,self.events):widget.clear()
        self.status.setText('Đang đọc Job '+str(jid) if jid else 'Chọn Job GPT để xem');self.refresh()
    def showEvent(self,event):
        super().showEvent(event);self.timer.start();self.clock_timer.start();self.refresh()
    def hideEvent(self,event):
        self.timer.stop();self.clock_timer.stop();super().hideEvent(event)
    def refresh(self):
        # Independent read-only poll: never stall behind production/AI workers.
        try:generation,ok,result=self.results.get_nowait()
        except Empty:pass
        else:
            self.busy=False
            if generation==self.generation and self.isVisible():
                if ok:self.apply_snapshot(*result)
                else:self.status.setText('Không đọc được Gateway • giữ dữ liệu cũ; không gửi lại Job.')
        if self.busy or not self.jid or not self.isVisible():return
        self.busy=True;jid=self.jid;queue=self.results;generation=self.generation
        def run():
            try:
                d=m.read_descriptor();m.status(d);obj=m.action(d,'monitor',job_id=jid)
                from .hf16_readable import readable_output
                queue.put((generation,True,(obj,readable_output(obj.get('output') or ''))))
            except Exception:queue.put((generation,False,None))
        Thread(target=run,daemon=True,name='HF16-readonly-monitor').start()
    def apply_snapshot(self,obj,summary):
        self.snapshot=obj;self.status.setText(str(obj.get('state'))+' • '+str(obj.get('model'))+' • '+str(obj.get('effort'))+' • '+str(obj.get('error') or '')+(' • PHẢN HỒI CHƯA HOÀN CHỈNH' if obj.get('partial') and obj.get('state')!='RUNNING' else ''))
        for widget,value in ((self.summary,summary),(self.output,obj.get('output') or ''),(self.prompt,obj.get('prompt') or ''),(self.events,json.dumps({'state':obj.get('state'),'created':obj.get('created'),'started':obj.get('started'),'updated':obj.get('updated'),'error':obj.get('error'),'diagnostics':obj.get('diagnostics',{})},ensure_ascii=False,indent=2))):
            if self.last_values.get(widget)==value:continue
            self.last_values[widget]=value;scroll=widget.verticalScrollBar();at_end=scroll.value()>=scroll.maximum()-3;old=scroll.value();cursor=widget.textCursor();start,end=cursor.selectionStart(),cursor.selectionEnd()
            widget.setPlainText(value)
            if start!=end and end<=len(value):
                from PySide6.QtGui import QTextCursor
                cursor=widget.textCursor();cursor.setPosition(start);cursor.setPosition(end,QTextCursor.KeepAnchor);widget.setTextCursor(cursor)
            scroll.setValue(scroll.maximum() if at_end else old)
        self.update_clock()
    def update_clock(self):
        obj=self.snapshot or {};d=obj.get('diagnostics',{});ms=d.get('elapsed_ms');seconds=None
        if type(ms) in (int,float):seconds=int(ms/1000)
        elif obj.get('state')=='RUNNING' and obj.get('started'):
            try:seconds=max(0,int((datetime.now(timezone.utc)-datetime.fromisoformat(obj['started'])).total_seconds()))
            except (ValueError,TypeError):pass
        elapsed='—' if seconds is None else f'{seconds//60:02d}:{seconds%60:02d}'
        usage=d.get('usage') or {};usage=usage if isinstance(usage,dict) else {};self.clock.setText('Thời gian  '+elapsed+'    |    Input  '+str(usage.get('input_tokens','—'))+'    |    Output  '+str(usage.get('output_tokens','—'))+'    |    Tổng  '+str(usage.get('total_tokens','—')))

class LiveMonitor(QDialog):
    def __init__(self,studio,jid):
        super().__init__(studio);self.setWindowTitle('GPT LIVE MONITOR — '+jid);self.resize(950,660)
        v=QVBoxLayout(self);self.pane=MonitorPane(studio,jid,self);v.addWidget(self.pane,1)
        b=QPushButton('Đóng giám sát (Job vẫn chạy)');b.clicked.connect(self.close);v.addWidget(b)
    @property
    def busy(self):return self.pane.busy
    def set_job(self,jid):self.setWindowTitle('GPT LIVE MONITOR — '+jid);self.pane.set_job(jid)
