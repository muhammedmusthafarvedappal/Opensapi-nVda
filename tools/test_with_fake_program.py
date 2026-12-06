import sys, types, os, time, tempfile, threading, importlib, json
def mod(name, **kw):
    m=types.ModuleType(name); m.__dict__.update(kw); sys.modules[name]=m; return m
cfg=tempfile.mkdtemp()
mod('globalVars',appArgs=types.SimpleNamespace(configPath=cfg))
LOGS=[]
mod('logHandler',log=types.SimpleNamespace(error=lambda *a,**k:LOGS.append(('ERR',a)),info=print,debugWarning=print))
class Notif:
    def __init__(s): s.handlers=[]
    def notify(s,**k):
        for h in list(s.handlers): h(**k)
IDX=Notif(); DONE=Notif()
class SD:
    VoiceSetting=RateSetting=PitchSetting=VolumeSetting=staticmethod(lambda:object())
    def __init__(s): pass
class VI:
    def __init__(s,i,n,l=None): s.id,s.displayName,s.language=i,n,l
class DS:
    def __init__(s,id,*a,**k): s.id=id
fed=[]; fmts=[]
class WP:
    def __init__(s,**k): fmts.append((k.get('samplesPerSec'),k.get('bitsPerSample')))
    def feed(s,d,onDone=None): fed.append((time.time(),len(d)))
    def stop(s): pass
    def close(s): pass
    def pause(s,x): pass
mod('config',conf={'audio':{'outputDevice':'d'}}); mod('nvwave',WavePlayer=WP)
class IC:
    def __init__(s,i): s.index=i
mod('speech'); mod('speech.commands',BreakCommand=type('B',(),{'__init__':lambda s,t:setattr(s,'time',t)}),CharacterModeCommand=type('C',(),{}),IndexCommand=IC,LangChangeCommand=type('L',(),{}))
mod('synthDriverHandler',SynthDriver=SD,VoiceInfo=VI,synthIndexReached=IDX,synthDoneSpeaking=DONE)
mod('autoSettingsUtils'); mod('autoSettingsUtils.driverSetting',NumericDriverSetting=DS)
mod('globalPluginHandler',GlobalPlugin=type('G',(),{'__init__':lambda s:None,'terminate':lambda s:None}))
mod('gui',mainFrame=None,messageBox=lambda *a,**k:None); mod('ui',message=lambda m:None)
mod('wx',ID_ANY=0,EVT_MENU=1,CallAfter=lambda f,*a:f(*a),YES=2,YES_NO=3,ICON_QUESTION=4,OK=5,ICON_INFORMATION=6,ICON_ERROR=7,ID_OK=8,Dialog=object,CAPTION=1,EVT_CLOSE=1,EVT_BUTTON=1,ID_CANCEL=9,FD_OPEN=1,FD_MULTIPLE=2)
os.environ['OPENSAPI4_API']='http://127.0.0.1:8771/latest'
pkg=types.ModuleType('synthDrivers'); pkg.__path__=['/home/claude/opensapi4addon/synthDrivers']; sys.modules['synthDrivers']=pkg
sys.path.insert(0,'/home/claude/opensapi4addon'); sys.path.insert(0,'/home/claude/opensapi4addon/globalPlugins')
from synthDrivers._opensapi4 import common
setup=importlib.import_module('openSapi4Setup')
print('installed before:',common.installed())
prog=[]
n=setup.download_all(lambda f,t='':prog.append((round(f,2),t)))
print('download + unpack ok: %d voices found | progress ends at %s | installed now: %s'%(n,prog[-1],common.installed()))
m=importlib.import_module('synthDrivers.opensapi4')
d=m.SynthDriver()
print('voices:',[(k,v.displayName) for k,v in d._get_availableVoices().items()])
got=threading.Event(); IDX.handlers.append(lambda **k: got.set()); done=threading.Event(); DONE.handlers.append(lambda **k: done.set())
def say(text,vals=None):
    got.clear(); n0=len(fed); t=time.time(); d.speak([text,IC(1)]); got.wait(10); time.sleep(0.3)
    return round(time.time()-t,2),round(sum(n for _,n in fed[n0:])/(2*22050.0),2)
print('Sam: index after %.2fs, %.2fs of audio'%say('Hello, this is a test. And a second sentence follows here.'))
d._set_voice('Adult Male #1, American English (TruVoice)'); print('TruVoice: index after %.2fs, %.2fs of audio (11025 Hz)'%say('Hello world.'))
print('player formats opened:',fmts)
# cancel in the middle of a long text: the next text must come quickly
d._set_voice('Sam'); d.speak(['A very long text. '*30,IC(2)]); time.sleep(0.3); t=time.time(); n0=len(fed); d.cancel(); d.speak(['Next.',IC(3)])
while len(fed)==n0 and time.time()-t<10: time.sleep(0.01)
print('after cancel the next text started in %.2fs'%(time.time()-t))
# backslashes are read as text (the request says tagged false)
print('errors:',[l[1][0] for l in LOGS if l[0]=='ERR'] or 'none')
d.terminate()
setup.shutil.rmtree(common.DATA,ignore_errors=True); print('after delete installed:',common.installed())
