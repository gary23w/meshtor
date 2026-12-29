"""Integration test on live Tor. Uses a fresh discovery label and ephemeral state."""
import os,tempfile,time,sys,subprocess,threading,secrets,socket,struct,ssl
from pathlib import Path
start=time.monotonic()
def msg(*s):print(int(time.monotonic()-start),*s,flush=True)
lab=secrets.token_hex(18)
procs=[]; history=[]
if len(sys.argv)!=3 or sys.argv[1]!="--live-tor" or not __debug__:
 raise SystemExit("Run python3 tests/live_peers.py --live-tor out/bin/live with assertions enabled")
exe=Path(sys.argv[2]).resolve()
with tempfile.TemporaryDirectory(prefix="mttrial-",dir="/dev/shm") as w:
 def launch(name,offset):
  folder=Path(w)/name
  folder.mkdir(mode=0o700)
  env=dict(HOME=str(folder),PATH=os.environ['PATH'],TMPDIR=str(folder),XDG_DATA_HOME=str(folder/'data'),XDG_STATE_HOME=str(folder/'state'),XDG_CACHE_HOME=str(folder/'cache'),MT_LAB=lab,MT_OFFSET=str(offset),RUST_LOG='off')
  p=subprocess.Popen([exe],cwd=folder,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
  p.lines=[];p.addr=str(folder/'control');p.offset=offset;procs.append(p)
  def drain():
   for l in p.stdout:
    if len(p.lines)<100:p.lines.append(l.decode('utf8','replace'))
  threading.Thread(target=drain,daemon=True).start()
  return p
 def stop(p):
  if p.poll() is None:
   p.terminate()
   try:p.wait(5)
   except subprocess.TimeoutExpired:p.kill();p.wait()
 def info(p):
  if p.poll()!=None:
   raw=' '.join(p.lines).lower()
   msg("startup error",p.returncode,[v for v in ('panic','bootstrap','config','service','refused','permissions','unavailable','address','onion','timeout','invalid','unsupported','denied','no such file','keystore') if v in raw])
   raise RuntimeError('peer exited')
  try:
   with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(2);s.connect(p.addr);s.sendall(b'INFO\n')
    return int(s.recv(120).split()[0])
  except (OSError,IndexError):return -1
 def until(fn,secs):
  limit=time.monotonic()+secs
  while time.monotonic()<limit:
   if fn():return True
   time.sleep(1)
  return False
 def front(p):
  p.zone=socket.socket(socket.AF_UNIX)
  p.zone.settimeout(5);p.zone.connect(p.addr);p.zone.sendall(b'ZONE\nweb home.mesh\n')
  assert p.zone.recv(3)==b'OK\n'
  name='example.com'
  for proto in ['udp','tcp']:
   query=b'\x08\x07\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01'
   with socket.socket(type=socket.SOCK_DGRAM if proto=='udp' else socket.SOCK_STREAM) as s:
    s.settimeout(20);s.connect(('127.0.0.1',p.offset))
    s.sendall(query if proto=='udp' else struct.pack('!H',len(query))+query)
    data=s.recv(512)
    if proto=='tcp':data=data[2:]+(s.recv(512) if len(data)==2 else b'')
    msg('DNS',proto,len(data),'answers',data[7],'rcode',data[3]&15)
    assert data[:2]==query[:2] and data[7]>0 and (data[3]&15)==0
  for port in [1,2]:
   with socket.create_connection(('127.0.0.1',p.offset+port),timeout=55) as s:
    if port==1:
     s.sendall(b'\x05\x01\x00');assert s.recv(2)==b'\x05\x00'
     s.sendall(b'\x05\x01\x00\x03'+bytes([len(name)])+name.encode()+b'\x01\xbb')
     assert s.recv(10)[1]==0
    else:
     s.sendall(f'CONNECT {name}:443 HTTP/1.1\r\nHost: {name}:443\r\n\r\n'.encode())
     assert b'200 Connection Established' in s.recv(300)
    with ssl.create_default_context().wrap_socket(s,server_hostname=name) as secure:
     secure.sendall(f'GET / HTTP/1.1\r\nHost: {name}\r\nConnection: close\r\n\r\n'.encode())
     data=secure.recv(4096)
     msg('TLS over proxy',port,'HTTP',data.split()[1])
     assert data.split()[1]==b'200'
 try:
  msg('Launching first isolated boot')
  a=launch('a',31321)
  assert until(lambda:info(a)>=0,155)
  msg('Initial peer ready')
  try:front(a)
  except Exception as e:msg('gateway failure',type(e).__name__);history.append('web')
  while time.monotonic()-start<60:time.sleep(1)
  b=launch('b',31331)
  assert until(lambda:info(b)>=0,165)
  msg('Second peer ready')
  assert until(lambda: info(a)==info(b)==1,240)
  msg('Auto-discovery and reciprocal live link verified')
  with socket.socket(socket.AF_UNIX) as qa,socket.socket(socket.AF_UNIX) as qb:
   for s,p in [(qa,a),(qb,b)]:s.settimeout(30);s.connect(p.addr);s.sendall(b'CHAT\n')
   time.sleep(1)
   v=secrets.token_hex(20).encode()+b'\n'
   qa.sendall(v);assert qb.recv(900).endswith(v)
   qb.sendall(v);assert qa.recv(900).endswith(v)
   assert all(v.strip() not in ''.join(p.lines).encode() for p in [a,b])
   msg('Two way random test payload received without logging content')
  stop(b)
  assert until(lambda:info(a)==0,130)
  msg('Disconnected peer removed')
  c=launch('c',31341)
  assert until(lambda:info(c)==1 and info(a)==1,245)
  msg('Fresh third peer linked automatically')
  assert not history,history
 finally:
  for p in procs:stop(p)
msg("Live service tests complete, transient lab and identities removed")
