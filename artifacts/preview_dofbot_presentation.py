"""Local approximate slide previews and font-metric audit (not Office rendering)."""
import pathlib, sys, json, math
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'artifacts/ppt_tools'))
from pptx import Presentation
from PIL import Image, ImageDraw, ImageFont
from pptx.enum.shapes import MSO_SHAPE_TYPE, MSO_SHAPE
from io import BytesIO
OUT=ROOT/'presentations/dofbot_vision_sorting'
deck_name=sys.argv[1] if len(sys.argv)>1 else 'DOFBOT_vision_sorting_detailed.pptx'
suffix=('_process' if deck_name=='DOFBOT_process_story.pptx' else
       ('_L2' if deck_name=='DOFBOT_L2_main_100mm_2markers.pptx' else
        ('_main_100mm' if deck_name=='DOFBOT_main_100mm_2markers.pptx'
         else ('_easy' if deck_name.endswith('_easy.pptx') else ''))))
PRE=OUT/('previews'+suffix);PRE.mkdir(exist_ok=True)
prs=Presentation(OUT/deck_name)
S=120; W=1600; H=900;EMU=914400
fontdir=pathlib.Path('C:/Windows/Fonts')
def xy(v):return float(v)/EMU*S
def getfont(name,size,bold=False):
    fn='consolab.ttf' if name=='Consolas' and bold else ('consola.ttf' if name=='Consolas' else ('malgunbd.ttf' if bold else 'malgun.ttf'))
    return ImageFont.truetype(str(fontdir/fn),max(1,round(size*S/72)))
def fillcolor(fill,default=None):
    try:return '#'+str(fill.fore_color.rgb)
    except Exception:return default
def fontcolor(font,default='#23354A'):
    try:return '#'+str(font.color.rgb)
    except Exception:return default
def wrap(t,font,width):
    # Preserve spaces and explicit line breaks; approximate Office Korean wrapping.
    result=[]
    for raw in t.split('\n'):
        if not raw:result.append('');continue
        buf=''
        for c in raw:
            if buf and font.getlength(buf+c)>width:
                # Prefer spaces for Latin text but allow character wrapping for CJK.
                k=buf.rfind(' ')
                if k>len(buf)*.55 and not any('\uac00'<=z<='\ud7a3' for z in buf[k+1:]):
                    result.append(buf[:k]);buf=buf[k+1:]+c
                else:result.append(buf);buf=c
            else:buf+=c
        result.append(buf)
    return result
warnings=[]
def draw_tf(draw,tf,x,y,w,h,slide,shape,anchor=None):
    ml,mr,mt,mb=[xy(getattr(tf,'margin_'+a,0) or 0) for a in ['left','right','top','bottom']]
    x+=ml;y+=mt;w-=ml+mr;h-=mt+mb; top=y
    blocks=[];total=0
    for p in tf.paragraphs:
        f=p.font; size=f.size.pt if f.size else 16; font=getfont(f.name or '맑은 고딕',size,f.bold)
        lines=wrap(p.text,font,max(1,w)); step=size*S/72*1.3
        # line_spacing is explicitly 1.12 in generated text boxes.
        step*=float(p.line_spacing) if isinstance(p.line_spacing,float) else 1.0
        after=xy(p.space_after) if p.space_after else 0
        blocks.append((p,font,lines,step,size));total+=step*len(lines)+after
    # Ignore trailing paragraph spacing for overflow audit.
    if blocks:total-=xy(tf.paragraphs[-1].space_after) if tf.paragraphs[-1].space_after else 0
    if total>h+5 and any(p.text.strip() for p in tf.paragraphs):
        warnings.append({'slide':slide,'shape':shape,'height_px':round(h),'estimated_text_px':round(total),'text':tf.text[:110]})
    if anchor==3:y+=max(0,h-total)
    elif anchor==2:y+=max(0,(h-total)/2)
    for p,font,lines,step,size in blocks:
        color=fontcolor(p.font)
        for value in lines:
            xx=x
            if p.alignment==2:xx+=max(0,(w-font.getlength(value))/2)
            elif p.alignment==3:xx+=max(0,w-font.getlength(value))
            draw.text((xx,y),value,font=font,fill=color,anchor='lt');y+=step
        y+=xy(p.space_after) if p.space_after else 0

for i,slide in enumerate(prs.slides,1):
    im=Image.new('RGB',(W,H),fillcolor(slide.background.fill,'#F4F6F9'));d=ImageDraw.Draw(im)
    for sh in slide.shapes:
        x,y,w,h=map(xy,[sh.left,sh.top,sh.width,sh.height])
        if sh.shape_type==MSO_SHAPE_TYPE.PICTURE:
            pic=Image.open(BytesIO(sh.image.blob)).convert('RGB').resize((round(w),round(h)),Image.Resampling.LANCZOS);im.paste(pic,(round(x),round(y)));continue
        if sh.has_table:
            yy=y
            for row in sh.table.rows:
                xx=x;rh=xy(row.height)
                for col,cell in zip(sh.table.columns,row.cells):
                    cw=xy(col.width);d.rectangle((xx,yy,xx+cw,yy+rh),fill=fillcolor(cell.fill,'white'))
                    draw_tf(d,cell.text_frame,xx,yy,cw,rh,i,sh.name+' cell',int(cell.vertical_anchor or 2));xx+=cw
                yy+=rh
            continue
        if sh.shape_type==MSO_SHAPE_TYPE.LINE:
            color=fillcolor(sh.line.fill,'#007F85');ww=max(1,round((sh.line.width.pt if sh.line.width else 1)*S/72))
            # Connectors can run upward, so honor x/y flip.
            flipv=sh._element.xpath('./p:spPr/a:xfrm')
            fv=flipv[0].get('flipV')=='1' if flipv else False
            d.line((x,y+h if fv else y,x+w,y if fv else y+h),fill=color,width=ww);continue
        fc=fillcolor(sh.fill) if hasattr(sh,'fill') else None
        if fc:
            if getattr(sh,'auto_shape_type',None)==MSO_SHAPE.RIGHT_ARROW:
                d.polygon([(x,y+h*.25),(x+w*.6,y+h*.25),(x+w*.6,y),(x+w,y+h*.5),(x+w*.6,y+h),(x+w*.6,y+h*.75),(x,y+h*.75)],fill=fc)
            elif getattr(sh,'auto_shape_type',None)==MSO_SHAPE.OVAL:
                stroke=fillcolor(sh.line.fill,fc)
                ww=max(1,round((sh.line.width.pt if sh.line.width else 1)*S/72))
                d.ellipse((x,y,x+w,y+h),fill=fc,outline=stroke,width=ww)
            else:d.rounded_rectangle((x,y,x+w,y+h),radius=8 if getattr(sh,'auto_shape_type',None)==MSO_SHAPE.ROUNDED_RECTANGLE else 0,fill=fc)
        if sh.has_text_frame and sh.text.strip():draw_tf(d,sh.text_frame,x,y,w,h,i,sh.name)
    im.save(PRE/f'slide-{i:02}.png')
    print('preview',i,flush=True)

# Compact contact sheet, to review the visual sequence at a glance.
cw,ch=400,225; sheet=Image.new('RGB',(cw*5,ch*math.ceil(len(prs.slides)/5)),'white')
for i in range(len(prs.slides)):
    pic=Image.open(PRE/f'slide-{i+1:02}.png');pic.thumbnail((cw,ch));sheet.paste(pic,((i%5)*cw,(i//5)*ch))
sheet.save(OUT/('전체_슬라이드_미리보기'+suffix+'.jpg'),quality=90)
(OUT/('layout_audit'+suffix+'.json')).write_text(json.dumps({'renderer':'Pillow approximate preview; not Microsoft Office rendering','warnings':warnings},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'warnings':len(warnings),'details':warnings},ensure_ascii=False),flush=True)
