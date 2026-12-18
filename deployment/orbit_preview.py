"""Temporary authenticated UI review gateway, separate from the checked-out ORBIT source."""
import os,sys,sqlite3,subprocess,time,threading,signal,re,urllib.request,urllib.error,http.cookiejar,http.client,json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from pathlib import Path
host=os.environ['ORBIT_PREVIEW_HOST'].lower()
if not re.fullmatch(r'[a-z0-9.-]+\.up\.railway\.app',host):raise SystemExit('Invalid preview host')
origin='https://'+host
password=os.environ['ORBIT_PREVIEW_PASSWORD']
if len(password)<20:raise SystemExit('Strong preview password required')
backend='http://127.0.0.1:8787';db=Path(os.getenv('AI_COMPANY_DB','/data/company.sqlite'))
env=dict(PATH=os.environ['PATH'],LANG='C.UTF-8',HOME=os.getenv('HOME','/tmp'),AI_PROVIDER='demo',AI_HOST='127.0.0.1',AI_PORT='8787',AI_COMPANY_DB=str(db),ORBIT_PROVIDER_ADMINS='review-admin',PYTHONDONTWRITEBYTECODE='1',PYTHONUNBUFFERED='1',ORBIT_GITHUB_WRITES='0')
process=subprocess.Popen([sys.executable,'backend/server.py'],env=env)
try:
 for i in range(100):
  if process.poll() is not None:raise RuntimeError('ORBIT backend exited')
  try:
   with urllib.request.urlopen(backend+'/account.html',timeout=.5) as response:
    if response.status==200:break
  except OSError:time.sleep(.2)
 else:raise RuntimeError('ORBIT backend startup timed out')
 sys.path.insert(0,'backend')
 import auth_store
 with sqlite3.connect(db) as c:
  auth_store.ensure_schema(c)
  if not c.execute("SELECT 1 FROM auth_users WHERE id='review-admin'").fetchone():auth_store.create_user(c,'review-admin',password)
  for row in c.execute('select id from projects').fetchall():auth_store.grant(c,'review-admin',row[0],'owner')
 # Seed synthetic example through native ORBIT HTTP API; never pretend AI output is real.
 jar=http.cookiejar.CookieJar(); opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar));csrf=''
 def api(path,body=None):
  req=urllib.request.Request(backend+path,headers={'Origin':backend,'X-ORBIT-UI':'1','X-ORBIT-CSRF':csrf,'Content-Type':'application/json'},data=None if body is None else json.dumps(body,ensure_ascii=False).encode())
  with opener.open(req,timeout=12) as r:return json.loads(r.read())
 try:
  csrf=api('/api/auth/login',{'user':'review-admin','password':password})['csrf_token']
  projects=api('/api/bootstrap')['projects']
  if not any(p['name']=='ORBIT UI Review - Demo' for p in projects):
   pid=api('/api/projects',{'name':'ORBIT UI Review - Demo','idea':'Ứng dụng Web lưu và tìm kiếm ghi chú nội bộ. Chỉ dữ liệu demo phục vụ UI review.','platform':'Web app'})['project_id'];p='/api/projects/'+pid
   api(p+'/run',{'mode':'next'})
   doc={'problem':'Nhân viên cần lưu và tìm ghi chú nội bộ.','goals':['Lưu và tìm ghi chú'],'users':['Nhân viên'],'scope':['Lưu ghi chú','Tìm theo tiêu đề'],'out_of_scope':['Dịch vụ bên ngoài'],'assumptions':['Dữ liệu mẫu'],'open_questions':[],'requirements':[{'id':'REQ-1','kind':'functional','description':'Người dùng lưu ghi chú và tìm theo tiêu đề.','priority':'must','acceptance':['Lưu tiêu đề hợp lệ']},{'id':'REQ-2','kind':'nonfunctional','description':'Ứng dụng từ chối tiêu đề rỗng.','priority':'must','acceptance':['Không lưu tiêu đề rỗng']}],'stories':[{'id':'US-1','actor':'Nhân viên','goal':'Lưu và tìm ghi chú','benefit':'Tra cứu nhanh','requirements':['REQ-1','REQ-2']}]}
   v=api(p+'/requirements',{'expected_version':0,'document':doc})['current'];api(p+'/requirements/approve',{'version':v['version'],'digest':v['digest'],'confirmation':'APPROVE PRODUCT REQUIREMENTS'})
   src=api(p+'/planning')['requirements_input'];api(p+'/planning/seed',{'expected_version':0,'requirements_version':src['version'],'requirements_digest':src['digest'],'confirmation':'CREATE PLAN DRAFT'})
   api('/api/coding/start',{'project_id':pid,'spec':'Tạo hàm Python chuẩn hóa tiêu đề ghi chú và unit test. Demo only.'})
  api('/api/auth/logout',{})
 except Exception as e:print('Optional demo seed incomplete:',type(e).__name__,flush=True)
 class Gateway(BaseHTTPRequestHandler):
  protocol_version='HTTP/1.0'
  def log_message(self,*a):pass
  def reply(self,status,body=b''):
   self.send_response(status);self.send_header('Content-Type','text/plain; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('Connection','close');self.end_headers();self.wfile.write(body)
  def do_GET(self):self.forward()
  def do_POST(self):self.forward()
  def forward(self):
   if self.path=='/healthz' and self.command=='GET':
    return self.reply(200 if process.poll() is None else 503,b'OK' if process.poll() is None else b'Backend unavailable')
   if self.headers.get('Host','').lower()!=host:return self.reply(403,b'Host rejected')
   if self.headers.get('X-Forwarded-Proto','').lower()!='https':return self.reply(403,b'HTTPS required')
   target=urlsplit(self.path)
   if target.scheme or target.netloc or not target.path.startswith('/') or target.path.startswith('//'):return self.reply(400,b'Invalid path')
   if self.command=='POST':
    if self.headers.get('Origin')!=origin:return self.reply(403,b'Origin rejected')
    # No writes to a GitHub repository, provider settings, or emergency protection in this temporary review service.
    if target.path in ('/api/github/draft-pr','/api/provider/settings','/api/provider/probe','/api/provider/models','/api/provider/resources/models','/api/provider/protection/stop','/api/provider/rates'):return self.reply(403,b'Not enabled in demo review')
   if self.headers.get('Transfer-Encoding'):return self.reply(400,b'Transfer encoding rejected')
   try:n=int(self.headers.get('Content-Length','0'))
   except ValueError:return self.reply(400,b'Invalid length')
   if n<0 or n>65536:return self.reply(413,b'Body too large')
   body=self.rfile.read(n) if n else None
   headers={'Host':'127.0.0.1:8787'}
   for k in ('Content-Type','Cookie','X-ORBIT-UI','X-ORBIT-CSRF'):
    if self.headers.get(k):headers[k]=self.headers[k]
   if self.command=='POST':headers['Origin']=backend
   conn=http.client.HTTPConnection('127.0.0.1',8787,timeout=20)
   try:
    conn.request(self.command,self.path,body,headers);r=conn.getresponse();data=r.read(12_000_001)
    if len(data)>12_000_000:return self.reply(413,b'Response too large')
    self.send_response(r.status)
    for k,v in r.getheaders():
     if k.lower() in ('content-type','content-disposition','location'):
      self.send_header(k,v.replace(backend,origin) if k.lower()=='location' else v)
     elif k.lower()=='set-cookie':
      self.send_header(k,v if re.search(r'(?i);\s*secure(?:;|$)',v) else v+'; Secure')
    self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY');self.send_header('Strict-Transport-Security','max-age=86400');self.send_header('Content-Length',str(len(data)));self.send_header('Connection','close');self.end_headers();self.wfile.write(data)
   except (OSError,http.client.HTTPException):self.reply(502,b'ORBIT backend unavailable')
   finally:conn.close()
 gateway=ThreadingHTTPServer(('0.0.0.0',int(os.getenv('PORT','8080'))),Gateway)
 gateway.daemon_threads=True
 print('Authenticated ORBIT demo preview ready',flush=True)
 gateway.serve_forever()
finally:
 process.terminate()
 try:process.wait(timeout=5)
 except subprocess.TimeoutExpired:process.kill()
