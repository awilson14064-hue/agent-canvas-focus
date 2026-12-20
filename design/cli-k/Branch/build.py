from pathlib import Path
def save(name,w,h,body):
 s=f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{body}</svg>'
 Path(name+".svg").write_text(s)
 import subprocess
 subprocess.run(["ffmpeg","-v","error","-y","-i",name+".svg","-frames:v","1",name+".png"],check=True)
def at(x,y,z,s):return f'<g transform="translate({x} {y}) scale({z})">{s}</g>'
navy='#101e31';cyan='#78e6f4';purple='#b99afa';white='#effbff'
icon=f'''<rect width="128" height="128" rx="28" fill="{navy}"/>
<g fill="none" stroke="{cyan}" stroke-width="6" stroke-linejoin="round" stroke-linecap="round">
<path d="M89 37 63 64 89 91"/>
<rect x="14" y="24" width="49" height="80" rx="9"/>
<rect x="89" y="21" width="25" height="32" rx="7"/>
<rect x="89" y="75" width="25" height="32" rx="7" stroke="{purple}"/>
<path d="M26 55 35 64 26 73 M43 73H51" stroke="{white}"/></g>'''
def word(sep):
 return f'''<g fill="none" stroke="{cyan}" stroke-width="9" stroke-linejoin="round">
 <path d="M36 31C24 18 5 26 5 43S24 68 36 55 M46 5H59V50Q59 62 71 62H78 M88 26H101V62 M87 62H116"/>
 <circle fill="{cyan}" stroke="none" cx="101" cy="7" r="5.6"/>
 <path stroke="{purple}" d="{sep}"/>
 <path stroke="{white}" d="M178 4V66 M217 5L179 39 M193 27L219 65"/></g>'''
a,b,c=[word(s) for s in ['M125 69H164','M128 23L151 43 128 63','M132 20V66 M151 20V66']]
save('cli_K',512,512,at(0,0,4,icon))
save('cli_K-horizontal',1230,384,'<rect width="1230" height="384" rx="84" fill="#101e31"/>'+at(0,0,3,icon)+at(462,70,3.3,a))
def label(x,y,t,size=18,col='#aabed1',weight=500):
 return f'<text x="{x}" y="{y}" font-family="DejaVu Sans" font-size="{size}" font-weight="{weight}" fill="{col}">{t}</text>'
s='<rect width="1200" height="638" fill="#080f1b"/>'
s+=label(54,53,'AGENT CANVAS FOCUS     /     IDENTITY STUDY     02',15,cyan,700)+label(935,53,'DESIGN REVIEW',15)
s+=at(90,107,1.95,icon)+at(442,132,2.66,a)
s+=label(448,387,'The cursor leads into the K. Its two arms link the windows.',21,white)
s+='<path stroke="#29394b" d="M54 438H1146 M54 638H1146"/>'
for i,(mark,title) in enumerate(zip([a,b,c],['01    Cursor','02    Prompt','03    Parallel bars'])):
 x=64+i*378;s+=at(x,474,1.06,mark)+label(x,601,title,18,cyan if not i else '#aabed1')
save('Comparison',1200,638,s)
