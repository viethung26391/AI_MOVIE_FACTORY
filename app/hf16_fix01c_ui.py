"""FIX01D: project scoped explicit capability probes, fixed controls above results."""
import json,uuid,time
from PySide6.QtWidgets import QWidget,QVBoxLayout,QGridLayout,QLabel,QPushButton,QPlainTextEdit,QComboBox,QHBoxLayout
from .hf16_ai_router import MuseText, text_receipts,receipt_detail
from .hf16_muse_contract import probe_payload


class CinemaLab(QWidget):
    def __init__(self,st):
        super().__init__();self.st=st;v=QVBoxLayout(self);v.setContentsMargins(12,10,12,10);v.setSpacing(8)
        v.addWidget(QLabel('CINEMA LAB · Kiểm thử thực tế, không giả lập PASS'))
        g=QGridLayout();v.addLayout(g);self.controls=[]
        for i,(title,fn) in enumerate([('Kiểm tra hợp đồng Muse (không gửi AI)',self.capabilities),('TEST Muse Text JSON (1 Job thật)',self.text),('TEST Muse JSON lồng nhau (1 Job thật)',self.nested),('TEST GPT Context (công cụ hiện có)',self.gpt),('Mở Test Muse MP4 / Music',lambda:st.hf12_shell.go(7)),('Test chỉ đạo 1 Shot',st.r8.test_direction),('Xuất ZIP chẩn đoán dự án',st.r8.export_direction)]):
            b=QPushButton(title);b.clicked.connect(lambda _,fn=fn:st.safe(fn));g.addWidget(b,i//2,i%2);self.controls.append(b)
        row=QHBoxLayout();v.addLayout(row);self.size=QComboBox();self.size.addItems(['4','16','64']);row.addWidget(QLabel('Context mẫu (KB xấp xỉ)'));row.addWidget(self.size);b=QPushButton('TEST Muse Context (1 Job thật)');b.clicked.connect(lambda:st.safe(self.context));row.addWidget(b,1);self.controls.append(b)
        v.addWidget(QLabel('KẾT QUẢ · phạm vi từng bài test; không phải nghiệm thu toàn phim'))
        self.result=QPlainTextEdit();self.result.setReadOnly(True);self.result.setMinimumHeight(100);v.addWidget(self.result,1)
        self.result.setPlainText('Chưa kiểm thử. Chỉ bấm TEST khi muốn gửi AI thật.\nVision đa ảnh, nhiều tài khoản, giọng nói, Context 5 MB và phim dài tập: chưa nghiệm thu.')
    def adapter(self):
        st=self.st;st.gpt_panel.ready();pid=st.require_pid();home=st.store.path.parent
        return MuseText(st.muse_client(),home,pid,home/'hf16'/pid/'muse')
    def run(self,fn):
        if self.st.r8.busy() or self.st.workers:raise ValueError('Đang có tác vụ; chờ hoàn tất trước khi kiểm thử')
        self.result.setPlainText('Đang kiểm tra…')
        for b in self.controls:b.setEnabled(False)
        def finish(value):
            self.result.setPlainText(value)
            for b in self.controls:b.setEnabled(True)
        self.st.run_worker_custom(fn,lambda r:finish(json.dumps(r,ensure_ascii=False,indent=2)),lambda e:finish('FAIL / chưa xác minh: '+str(e)))
    def capabilities(self):
        m=self.adapter();self.run(m.check)
    def gpt(self):
        if self.st.confirm('Chủ động kiểm thử GPT riêng? Có thể gọi GPT dù dự án đang MUSE ONLY. Không sửa dữ liệu phim.'):self.st.gpt_panel.context_probe()
    def probe(self,kind,kb=4):
        if not self.st.confirm('Gửi đúng 1 nhiệm vụ văn bản Muse thật? Không sửa kịch bản hay Master.'):return
        m=self.adapter();nonce=uuid.uuid4().hex;prompt,expected=probe_payload(kind,nonce,kb)
        def work():
            start=time.monotonic();result=m.run_prompt(prompt,'CINEMA_LAB_TEXT' if kind=='SHORT' else 'CINEMA_LAB_'+kind)
            if result!=expected:raise ValueError('MUSE_PROBE_RESPONSE_MISMATCH')
            return {'state':'PASS','test':'MUSE_'+kind,'probe_id':nonce,'prompt_bytes':len(prompt.encode()),'result':result,'seconds':round(time.monotonic()-start,2),'scope':'one synthetic text request; no inference about production or max context'}
        self.run(work)
    def text(self):self.probe('SHORT')
    def nested(self):self.probe('NESTED')
    def context(self):self.probe('CONTEXT',int(self.size.currentText()))

class MuseReceiptPane(QWidget):
    def __init__(self,st):
        super().__init__();self.st=st;v=QVBoxLayout(self);v.addWidget(QLabel('MUSE TEXT · checkpoint đã lưu, không phải kết quả live mới'));self.out=QPlainTextEdit();self.out.setReadOnly(True);v.addWidget(self.out)
    def show_job(self,jid):
        for p in self.st.store.projects():
            for r in text_receipts(self.st.store.path.parent,p['id']):
                if r['id']==jid:self.out.setPlainText(json.dumps(receipt_detail(r),ensure_ascii=False,indent=2));return
        from .cp07_native_monitor import rows
        matches=[r for p in self.st.store.projects() for r in rows(self.st.store.path.parent,p['id']) if r['id']==jid]
        if len(matches)==1:
            self.out.setPlainText(json.dumps(matches[0],ensure_ascii=False,indent=2));return
        self.out.setPlainText('Không tìm thấy receipt cục bộ duy nhất.')
