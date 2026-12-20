from pathlib import Path
import gi
gi.require_version("GdkPixbuf","2.0")
from gi.repository import GdkPixbuf
from xml.etree import ElementTree as ET

def svg(name,inner,width=128,height=128):
    body=f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="CLIK linked terminals">\n'+inner+'\n</svg>'
    ET.fromstring(body)
    Path(name+'.svg').write_text(body)
def export(name,size,dest=None):
    pic=GdkPixbuf.Pixbuf.new_from_file_at_scale(name+'.svg',size,-1,True)
    pic.savev((dest or name)+'.png','png',[],[])
def mark(cyan='#78e6f4',purple='#b99afa',prompt='#effbff',tile=True):
    bg='<rect x="4" y="4" width="120" height="120" rx="27" fill="#101e31"/>' if tile else ''
    return f'''{bg}
<g stroke-linecap="round" stroke-linejoin="round" fill="none">
  <path stroke="{cyan}" stroke-width="4.5" d="M69 64h9 M88 42h-5a5 5 0 0 0-5 5v34a5 5 0 0 0 5 5h5"/>
  <rect x="17" y="25" width="52" height="78" rx="9" stroke="{cyan}" stroke-width="5.5"/>
  <rect x="88" y="25" width="24" height="34" rx="7" stroke="{cyan}" stroke-width="5.5"/>
  <rect x="88" y="69" width="24" height="34" rx="7" stroke="{purple}" stroke-width="5.5"/>
  <path d="M30 55l10 9-10 9 M48 73h9" stroke="{prompt}" stroke-width="5.5"/>
</g>'''
def mono(color):
    return mark(color,color,color,False)
def word(color):
    return f'''<g fill="none" stroke="{color}" stroke-width="10" stroke-linejoin="round" stroke-linecap="square">
    <path d="M49 17C42 10 37 8 29 8C13 8 6 20 6 35S13 62 29 62Q42 62 50 53"/>
    <path d="M71 9V61H103 M124 9V61 M149 9V61 M181 9L151 39 M164 27L184 61"/>
    </g>'''
def group(x,y,s,body):
    return f'<g transform="translate({x},{y}) scale({s})">{body}</g>'
def label(x,y,txt,col='#52667a',size=18):
    return f'<text x="{x}" y="{y}" font-family="DejaVu Sans Mono" font-size="{size}" fill="{col}" letter-spacing="1">{txt}</text>'
svg('CLIK',mark())
svg('CLIK-ink',mono('#101e31'))
svg('CLIK-white',mono('#ffffff'))
svg('CLIK-lockup',group(0,0,1,mark())+group(146,18,1.3,word('#101e31')),404,128)
svg('CLIK-small','''<rect width="16" height="16" rx="3.5" fill="#101e31"/>
<g fill="none" stroke="#78e6f4" stroke-width="1.1" stroke-linejoin="round">
<rect x="2" y="3" width="6.5" height="10" rx="1.25"/>
<path d="M8.5 8H10 M11.5 5H10V11H11.5"/>
<rect x="11.5" y="3" width="3" height="4" rx=".75"/>
<rect x="11.5" y="9" width="3" height="4" rx=".75" stroke="#b99afa"/>
<path d="M4 6.5L5.6 8 4 9.5" stroke="white" stroke-linecap="round"/>
</g>''',16,16)
for n in ('CLIK','CLIK-white','CLIK-ink','CLIK-lockup'):
    export(n,1024 if n!='CLIK-lockup' else 1616)
for n in (16,24,32,48,64,128,256,512):
    export('CLIK-small' if n<=24 else 'CLIK',n,'CLIK-'+str(n))
old=Path('../CLIK.svg').read_text().split('>',1)[1].split('</svg>')[0]
board='<rect width="1200" height="880" fill="#f4f6f7"/>'
board+=group(48,34,.82,mark()) + group(169,53,.96,word('#101e31')) + label(776,95,'COMMAND LINE INTEGRATION','#354d62',20)
board+='<path d="M52 166H1148" stroke="#b4c1c9"/>'
board+=label(60,216,'01   ORIGINAL')+label(450,216,'02   PROPOSED')+label(841,216,'03   ONE INK')
board+=group(55,246,2.42,old)+group(445,246,2.42,mark())+group(834,246,2.42,mono('#101e31'))
board+='<rect x="0" y="606" width="1200" height="274" fill="#101e31"/>'
board+=label(60,665,'CLIK   /   REVERSED','#8eb6c9')+label(640,665,'DESKTOP   /   ACTUAL PIXELS','#8eb6c9')
board+=group(40,692,1.15,mono('#ffffff'))+group(207,727,1.11,word('#ffffff'))
board+='<rect x="638" y="713" width="505" height="96" rx="21" fill="#f4f6f7"/>'
small=Path('CLIK-small.svg').read_text().split('>',1)[1].split('</svg>')[0]
for x,n in zip((697,792,887,982,1077),(16,24,32,48,64)):
    board+=group(x-n/2,761-n/2,n/(16 if n<32 else 128),small if n<32 else mark())+label(x-11,844,str(n),'#afc8da',16)
svg('Review',board,1200,880)
export('Review',1200)
