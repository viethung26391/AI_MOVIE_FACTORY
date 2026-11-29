"""Windows desktop control center. Python 3.12 64-bit."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import threading, queue, sys, struct, os, uuid, base64, webbrowser
from pathlib import Path
from gateway import Engine, Server
from managed_common import persistent_api_key
from gateway_core import VERSION, ProbeError, dump, sha, verify_manifest, read_zip, MAX_ZIP
BASE=Path(os.environ.get('LOCALAPPDATA',str(Path.home()))) / 'HungPV' / 'GPT2API_Gateway'

class UI:
 def __init__(self,root):
  self.root=root; root.title('HUNGPV GPT2API • FULL GATEWAY V1.0 HF03 MANAGED PREVIEW'); root.geometry('1180x760'); root.minsize(900,580)
  self.e=Engine(BASE); self.server=None; self.events=queue.Queue(); self.auth_cancel=threading.Event(); self.auth_busy=False; self.closing=False
  self.e.install_workflow((Path(__file__).parent/'workflow_v74.zip').read_bytes())
  self.e.install_workflow((Path(__file__).parent/'workflow_v75.zip').read_bytes())
  self.e.install_workflow((Path(__file__).parent/'workflow_v80.zip').read_bytes())
  self.e.install_workflow((Path(__file__).parent/'workflow_v81.zip').read_bytes())
  self.e.install_workflow((Path(__file__).parent/'workflow_v82.zip').read_bytes())
  self.e.install_workflow((Path(__file__).parent/'workflow_v83.zip').read_bytes())
  self.e.install_workflow((Path(__file__).parent/'workflow_v84.zip').read_bytes())
  style=ttk.Style(root); style.configure('Title.TLabel',font=('Segoe UI',19,'bold')); style.configure('Treeview',rowheight=27)
  top=ttk.Frame(root,padding=(16,12)); top.pack(fill='x'); ttk.Label(top,text='HUNGPV GPT2API',style='Title.TLabel').pack(side='left'); self.status=tk.StringVar(value='Đang chờ'); ttk.Label(top,textvariable=self.status).pack(side='right')
  ttk.Label(root,text='Gateway cá nhân cục bộ • ChatGPT plan • Không có API Key fallback • Không tự gửi Muse',padding=(16,0)).pack(anchor='w')
  bar=ttk.Frame(root,padding=8); bar.pack(fill='x'); ttk.Button(bar,text='Bắt đầu / Tiếp tục hàng đợi',command=self.resume).pack(side='left'); ttk.Button(bar,text='Tạm dừng nhận Job',command=self.e.halt).pack(side='left',padx=6); ttk.Button(bar,text='Quản lý hạn mức ChatGPT',command=lambda:webbrowser.open('https://chatgpt.com/settings/usage')).pack(side='right')
  tabs=ttk.Notebook(root); tabs.pack(fill='both',expand=True,padx=12,pady=8)
  self.acc=ttk.Frame(tabs,padding=12); self.play=ttk.Frame(tabs,padding=12); self.flow=ttk.Frame(tabs,padding=12); self.jobs=ttk.Frame(tabs,padding=12); self.api=ttk.Frame(tabs,padding=12)
  for frame,name in [(self.acc,'Tài khoản & Model'),(self.play,'Playground'),(self.flow,'Workflow / REQUEST'),(self.jobs,'Hàng đợi & Lịch sử'),(self.api,'API Server / Chẩn đoán')]:tabs.add(frame,text=name)
  self.account_tree=self.tree(self.acc,('label','status','models'),('Tài khoản','Phiên','Model khả dụng'),(240,180,150),height=9)
  line=ttk.Frame(self.acc); line.pack(fill='x',pady=8)
  ttk.Button(line,text='Thêm / Đăng nhập ChatGPT',command=lambda:self.signin(False)).pack(side='left'); ttk.Button(line,text='Đăng nhập lại tài khoản chọn',command=lambda:self.signin(True)).pack(side='left',padx=6); ttk.Button(line,text='Hủy đăng nhập',command=self.auth_cancel.set).pack(side='left'); ttk.Button(line,text='Kết thúc phiên cục bộ',command=self.logout).pack(side='left',padx=6)
  self.auth_status=tk.StringVar(value='Token chỉ tồn tại trong RAM; khi mở lại cần đăng nhập.'); ttk.Label(self.acc,textvariable=self.auth_status,wraplength=850).pack(anchor='w',pady=6); ttk.Label(self.acc,text='Thu hồi quyền OAuth từ ChatGPT Settings nếu muốn ngắt kết nối trên máy chủ.',wraplength=850).pack(anchor='w')
  self.model_list=tk.Text(self.acc,height=8,state='disabled',wrap='word'); self.model_list.pack(fill='both',expand=True); self.account_tree.bind('<<TreeviewSelect>>',lambda _:self.show_models())
  self.selectors(self.play,'p'); ttk.Label(self.play,text='Project ID (tách từng dự án)').pack(anchor='w'); self.project=ttk.Entry(self.play); self.project.insert(0,'PLAYGROUND'); self.project.pack(fill='x',pady=4)
  ttk.Label(self.play,text='Prompt (không gửi mật khẩu, token hoặc dữ liệu không có quyền chia sẻ)').pack(anchor='w'); self.prompt=tk.Text(self.play,height=12,wrap='word'); self.prompt.pack(fill='both',expand=True,pady=4)
  ttk.Button(self.play,text='Đưa Prompt vào hàng đợi',command=lambda:self.submit(False)).pack(anchor='w',pady=8)
  ttk.Label(self.flow,text='Kho Workflow — snapshot SHA-256',font=('Segoe UI',12,'bold')).pack(anchor='w'); self.wf=ttk.Combobox(self.flow,state='readonly'); self.wf.pack(fill='x',pady=6); ttk.Button(self.flow,text='Nhập Workflow ZIP (có SHA256SUMS.txt)',command=self.import_wf).pack(anchor='w'); self.selectors(self.flow,'f')
  self.req=tk.StringVar(); ttk.Label(self.flow,text='REQUEST ZIP text-only từ Movie Studio (PRODUCTION_PACKAGE hoặc REPAIR_SHOT)').pack(anchor='w',pady=(8,0)); ttk.Entry(self.flow,textvariable=self.req,state='readonly').pack(fill='x'); ttk.Button(self.flow,text='Chọn REQUEST ZIP',command=self.choose_request).pack(anchor='w',pady=6)
  ttk.Label(self.flow,text='Kết quả là DRAFT_READY nếu qua kiểm tra cấu trúc giới hạn. Studio validator thực tế vẫn bắt buộc. Không hỗ trợ REQUEST có media, không tự duyệt, không tự nhập.',wraplength=870).pack(anchor='w',pady=8); ttk.Button(self.flow,text='Gửi REQUEST vào hàng đợi',command=lambda:self.submit(True)).pack(anchor='w')
  self.job_tree=self.tree(self.jobs,('project','model','kind','state','error'),('Dự án','Model','Task','Trạng thái','Lỗi'),(140,180,120,150,230),height=10)
  line=ttk.Frame(self.jobs); line.pack(fill='x',pady=6); ttk.Button(line,text='Hủy Job chọn',command=self.cancel_job).pack(side='left'); ttk.Button(line,text='Xem kết quả',command=self.view_job).pack(side='left',padx=5); ttk.Button(line,text='Lưu ZIP nháp / TXT',command=self.save_job).pack(side='left'); ttk.Button(line,text='Làm mới',command=self.refresh).pack(side='left',padx=5)
  self.result=tk.Text(self.jobs,wrap='word',height=10,state='disabled'); self.result.pack(fill='both',expand=True)
  ttk.Label(self.api,text='Local API • Chỉ 127.0.0.1 • Bearer key ngẫu nhiên mỗi lần bật',font=('Segoe UI',12,'bold')).pack(anchor='w'); self.port=tk.StringVar(value='8766'); row=ttk.Frame(self.api); row.pack(fill='x',pady=8); ttk.Label(row,text='Port:').pack(side='left'); ttk.Entry(row,textvariable=self.port,width=9).pack(side='left'); ttk.Button(row,text='Bật Gateway',command=self.start_api).pack(side='left',padx=5); ttk.Button(row,text='Tắt Gateway',command=self.stop_api).pack(side='left'); ttk.Button(row,text='Copy Local API Key',command=self.copy_key).pack(side='left',padx=5)
  self.allow=tk.BooleanVar(value=False); ttk.Checkbutton(self.api,text='Cho phép Tool cục bộ đã có key gửi yêu cầu GPT tự động (sử dụng hạn mức ChatGPT)',variable=self.allow,command=self.toggle_allow).pack(anchor='w'); self.api_info=tk.StringVar(value='OFF'); ttk.Label(self.api,textvariable=self.api_info).pack(anchor='w',pady=10)
  ttk.Button(self.api,text='Xuất JSON chẩn đoán (không chứa nội dung / token)',command=self.export).pack(anchor='w',pady=6); ttk.Button(self.api,text='Mở thư mục dữ liệu cục bộ',command=lambda:os.startfile(str(BASE))).pack(anchor='w'); ttk.Label(self.api,text='Đọc README_VI.md và API.md trong thư mục Tool. Prompt/kết quả được lưu trong SQLite cục bộ, không mã hóa; không chia sẻ database. Studio HF06 có Adapter cho PRODUCTION_PACKAGE; phải nghiệm thu thật, không tự duyệt.',wraplength=850).pack(anchor='w',pady=12)
  root.protocol('WM_DELETE_WINDOW',self.close); self.refresh(); root.after(500,self.tick)
 def tree(self,parent,cols,heads,widths,height):
  t=ttk.Treeview(parent,columns=cols,show='headings',height=height,selectmode='browse');
  for c,h,w in zip(cols,heads,widths):t.heading(c,text=h);t.column(c,width=w,stretch=True)
  t.pack(fill='x');return t
 def selectors(self,prefix,tag):
  row=ttk.Frame(prefix); row.pack(fill='x',pady=8); ttk.Label(row,text='Tài khoản:').pack(side='left'); ac=ttk.Combobox(row,width=28,state='readonly'); ac.pack(side='left',padx=4); ttk.Label(row,text='Model:').pack(side='left'); mo=ttk.Combobox(row,width=32,state='readonly');mo.pack(side='left',padx=4); ttk.Label(row,text='Suy luận:').pack(side='left'); ef=ttk.Combobox(row,width=9,state='readonly',values=['default','low','medium','high','xhigh']);ef.set('default');ef.pack(side='left'); setattr(self,tag+'ac',ac);setattr(self,tag+'mo',mo);setattr(self,tag+'ef',ef);ac.bind('<<ComboboxSelected>>',lambda _:self.update_models(tag));
 def selection(self,tree):return tree.selection()[0] if tree.selection() else None
 def replace_text(self,widget,s):widget.configure(state='normal');widget.delete('1.0','end');widget.insert('1.0',s);widget.configure(state='disabled')
 def show_models(self):
  k=self.selection(self.account_tree); self.replace_text(self.model_list,'\n'.join(f'{n} ({s})' for s,n in self.e.accounts.getmodels(k)))
 def update_models(self,tag):
  ac=getattr(self,tag+'ac'); mo=getattr(self,tag+'mo'); ix=ac.current(); k=self.profile_ids[ix] if 0<=ix<len(self.profile_ids) else None; old=mo.get(); vals=[s for s,n in self.e.accounts.getmodels(k)]; mo.configure(values=vals);mo.set(old if old in vals else (vals[0] if vals else ''))
 def refresh(self):
  profiles=self.e.accounts.profiles(); sel=self.selection(self.account_tree); wanted={x['id'] for x in profiles}
  for k in self.account_tree.get_children():
   if k not in wanted:self.account_tree.delete(k)
  for p in profiles:
   vals=(p['label'],'Đã kết nối' if p['connected'] else 'Cần đăng nhập',len(p['models']))
   if self.account_tree.exists(p['id']):self.account_tree.item(p['id'],values=vals)
   else:self.account_tree.insert('','end',iid=p['id'],values=vals)
  ready=[p for p in profiles if p['connected']]; old_ids=getattr(self,'profile_ids',[]); prev={tag:(old_ids[getattr(self,tag+'ac').current()] if 0<=getattr(self,tag+'ac').current()<len(old_ids) else None) for tag in ('p','f')};self.profile_ids=[p['id'] for p in ready]
  for tag in ('p','f'):
   ac=getattr(self,tag+'ac'); ac.configure(values=[p['label']+' · '+p['id'][:6] for p in ready]);
   if self.profile_ids:ac.current(self.profile_ids.index(prev[tag]) if prev[tag] in self.profile_ids else 0)
   else:ac.set('')
   self.update_models(tag)
  vals=self.e.workflows(); old=self.wf.get();self.wf.configure(values=vals);self.wf.set(old if old in vals else (vals[0] if vals else ''))
  jobs=self.e.store.list(); keep={j['id'] for j in jobs}
  for k in self.job_tree.get_children():
   if k not in keep:self.job_tree.delete(k)
  for j in jobs:
   vals=tuple(j.get(k) or '' for k in ('project','model','kind','state','error'))
   if self.job_tree.exists(j['id']):self.job_tree.item(j['id'],values=vals)
   else:self.job_tree.insert('',0,iid=j['id'],values=vals)
  self.status.set(('TẠM DỪNG: '+self.e.reason) if self.e.pause.is_set() else ('ĐANG XỬ LÝ' if self.e.current else 'SẴN SÀNG'))
 def tick(self):
  if self.closing:return
  try:
   while True:
    kind,v=self.events.get_nowait();self.auth_status.set(v)
    if kind=='done':self.auth_busy=False
  except queue.Empty:pass
  self.refresh();self.root.after(1000,self.tick)
 def signin(self,existing):
  if self.auth_busy:return
  k=self.selection(self.account_tree) if existing else None
  if existing and not k:messagebox.showwarning('Chọn tài khoản','Chọn một tài khoản trước.');return
  label=next((p['label'] for p in self.e.accounts.profiles() if p['id']==k),'') if k else simpledialog.askstring('Tài khoản mới','Đặt tên để nhận biết (không nhập mật khẩu).',initialvalue='GPT 01')
  if not label:return
  self.auth_busy=True;self.auth_cancel.clear();self.auth_status.set('Đang mở trình duyệt...')
  def run():
   try:self.e.accounts.signin(label,k,self.auth_cancel,lambda stage,status,msg:self.events.put(('info',msg)));self.events.put(('done','Đăng nhập và lấy model thành công.'))
   except ProbeError as x:self.events.put(('done','Không đạt: '+x.code))
   except Exception:self.events.put(('done','LOCAL_OR_PROTOCOL_ERROR'))
  threading.Thread(target=run,daemon=True).start()
 def logout(self):
  k=self.selection(self.account_tree)
  if not k:return
  try:self.e.accounts.logout(k);self.auth_status.set('Đã xóa phiên RAM. Chưa thu hồi quyền phía OpenAI.');self.refresh()
  except ProbeError as x:messagebox.showwarning('Tài khoản',x.code)
 def resume(self):
  if messagebox.askyesno('Bắt đầu','Các Job chờ sẽ sử dụng hạn mức ChatGPT của tài khoản đã chỉ định. Không tự đổi tài khoản. Tiếp tục?'):self.e.resume()
 def import_wf(self):
  p=filedialog.askopenfilename(filetypes=[('ZIP','*.zip')]);
  if not p:return
  try:
   if Path(p).stat().st_size>MAX_ZIP:raise ProbeError('ZIP_SIZE_LIMIT')
   key=self.e.install_workflow(Path(p).read_bytes());self.refresh();self.wf.set(key);messagebox.showinfo('Workflow','Đã lưu snapshot '+key[:12])
  except ProbeError as x:messagebox.showerror('Workflow',x.code)
  except Exception:messagebox.showerror('Workflow','Không thể đọc ZIP.')
 def choose_request(self):
  p=filedialog.askopenfilename(filetypes=[('ZIP','*.zip')]);
  if p:self.req.set(p)
 def submit(self,movie):
  tag='f' if movie else 'p'; ix=getattr(self,tag+'ac').current()
  try:
   if ix<0 or ix>=len(self.profile_ids):raise ProbeError('ACCOUNT_NOT_CONNECTED')
   j={'idem':uuid.uuid4().hex,'account':self.profile_ids[ix],'model':getattr(self,tag+'mo').get(),'effort':getattr(self,tag+'ef').get(),'project':self.project.get().strip()}
   if movie:
    p=Path(self.req.get());
    if not p.is_file() or p.stat().st_size>MAX_ZIP:raise ProbeError('REQUEST_FILE_INVALID')
    raw=p.read_bytes();meta=verify_manifest(read_zip(raw));j.update(project=meta['project_id'],workflow=self.wf.get(),request_b64=base64.b64encode(raw).decode()); j['idem']=sha((sha(raw)+self.wf.get()+j['account']+j['model']+j['effort']).encode())
   else:j['prompt']=self.prompt.get('1.0','end-1c')
   if not messagebox.askyesno('Xác nhận','Đưa Job vào hàng đợi? Nội dung sẽ gửi cho OpenAI, sử dụng hạn mức ChatGPT khi hàng đợi chạy.'):return
   jid=self.e.submit(j);self.refresh();messagebox.showinfo('Đã xếp hàng',jid)
  except ProbeError as x:messagebox.showerror('Job',x.code)
  except Exception:messagebox.showerror('Job','Dữ liệu không hợp lệ hoặc không đọc được.')
 def cancel_job(self):
  k=self.selection(self.job_tree)
  if k and messagebox.askyesno('Hủy','Hủy Job? Yêu cầu đã gửi có thể vẫn tính hạn mức. Không tự gửi lại.'):self.e.cancel_job(k)
 def view_job(self):
  j=self.e.store.get(self.selection(self.job_tree));
  if j:self.replace_text(self.result,f"{j['state']} | {j['error'] or ''}\n"+(j['answer'] or '')+'\n\n'+(j['diag'] or ''))
 def save_job(self):
  j=self.e.store.get(self.selection(self.job_tree));
  if not j or not (j['artifact'] or j['answer']):return
  ext='.zip' if j['artifact'] else '.txt';p=filedialog.asksaveasfilename(defaultextension=ext,initialfile='DRAFT_'+j['id'][:12]+ext)
  if p:Path(p).write_bytes(j['artifact'] or j['answer'].encode('utf-8'))
 def start_api(self):
  if self.server:return
  try:
   port=int(self.port.get());
   if not 1024<=port<=65535:raise ValueError()
   self.server=Server(self.e,port,api_key=persistent_api_key(BASE) if port==8766 else None); self.api_info.set(f'ON — http://127.0.0.1:{self.server.port}')
  except Exception:messagebox.showerror('API','Không mở được port. Chọn port khác.')
 def stop_api(self):
  self.allow.set(False);self.e.api_allowed=False
  if self.server:self.server.close();self.server=None
  self.api_info.set('OFF')
 def copy_key(self):
  if self.server:self.root.clipboard_clear();self.root.clipboard_append(self.server.key);messagebox.showinfo('Local key','Đã copy key cục bộ. Không chia sẻ. Key cổng 8766 được lưu DPAPI trên máy; cổng khác dùng key tạm thời.')
 def toggle_allow(self):
  self.e.api_allowed=bool(self.server and self.allow.get() and messagebox.askyesno('Quyền API','Cho phép client cục bộ đã có key gửi yêu cầu sử dụng hạn mức ChatGPT?')); self.allow.set(self.e.api_allowed)
 def export(self):
  p=filedialog.asksaveasfilename(defaultextension='.json',initialfile='GPT2API_GATEWAY_DIAGNOSTIC.json');
  if p:Path(p).write_text(dump(self.e.diagnostics()),encoding='utf-8')
 def close(self):
  if (self.e.current or self.auth_busy) and not messagebox.askyesno('Thoát','Đang xử lý. Dừng chờ cục bộ; Job đã gửi có thể vẫn tính hạn mức. Thoát?'):return
  self.closing=True;self.auth_cancel.set();self.e.halt();self.e.stop.set();self.e.cancel.set();self.stop_api();self.root.destroy()

def main():
 if sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8 or os.name!='nt':raise SystemExit('Windows / Python 3.12 64-bit required')
 BASE.mkdir(parents=True,exist_ok=True); import msvcrt
 with (BASE/'instance.lock').open('a+b') as lock:
  if lock.tell()==0:lock.write(b'0');lock.flush()
  lock.seek(0)
  try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
  except OSError:raise SystemExit('Gateway dang chay.')
  root=tk.Tk();UI(root);root.mainloop()
if __name__=='__main__':main()
