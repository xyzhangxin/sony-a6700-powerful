"""Qt presentation tokens matching macOS DesignSystem.swift; no device logic."""
from PySide6.QtCore import Qt, QEvent, QObject, QPoint, QRectF, QPointF, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPainterPath, QFont, QPixmap
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QFrame, QPushButton, QHBoxLayout, QVBoxLayout, QSizePolicy

INK='#1f2b2b'
ACCENT='#145e4f'
MUTED='#6e787a'
BACKGROUND='#f5f7f7'
AMBER='#a65c1a'
LINE='#e6e9e8'
STYLE='''
QWidget { color:#1f2b2b; font-size:12px; background:transparent; }
QMainWindow, QWidget#shell, QScrollArea, QWidget#page { background:#f5f7f7; }
QFrame#header, QFrame#steps, QFrame#footer { background:white; }
QFrame#panel, QFrame#featureList, QFrame#actionPanel { background:white; border:1px solid #e6e9e8; border-radius:12px; }
QFrame#tint { background:#edf3f1; border:0; border-radius:10px; }
QFrame#warning { background:#faf4ed; border:0; border-radius:10px; }
QFrame#separator { background:#e6e9e8; min-height:1px; max-height:1px; border:0; }
QLabel#title { font-size:23px; font-weight:700; }
QLabel#heading { font-size:14px; font-weight:600; }
QLabel#body { font-size:12px; }
QLabel#muted { color:#6e787a; font-size:11px; }
QLabel#small { color:#6e787a; font-size:10px; }
QLabel#accent { color:#145e4f; }
QLabel#amber { color:#a65c1a; }
QLabel#pill { color:#145e4f; background:#edf3f1; padding:6px 10px; border-radius:13px; font-size:11px; font-weight:600; }
QPushButton { background:#f0f2f1; border:0; border-radius:8px; padding:10px 18px; font-size:13px; font-weight:600; }
QPushButton:hover { background:#e4e9e7; }
QPushButton:pressed { background:#d9e2de; }
QPushButton#primary { background:#145e4f; color:white; }
QPushButton#primary:hover { background:#1e6b5b; }
QPushButton#destructive { background:#ad3833; color:white; }
QPushButton#destructive:hover { background:#972e29; }
QPushButton:disabled { color:#aab1ae; background:#edf0ee; }
QPushButton#primary:disabled { color:#f8faf9; background:#a9c2bb; }
QPushButton#destructive:disabled { color:#fbf7f6; background:#ddb5b2; }
QPushButton#link, QPushButton#quiet { background:transparent; color:#145e4f; font-size:11px; font-weight:400; padding:3px 0; border-radius:3px; }
QPushButton#quiet { color:#6e787a; }
QPushButton#link:hover, QPushButton#quiet:hover { color:#0b4538; background:#edf3f1; }
QPushButton#link:disabled, QPushButton#quiet:disabled { color:#b1b8b5; }
QFrame#segments { background:#eceeed; border-radius:7px; }
QPushButton#segment { background:transparent; font-size:12px; padding:4px 12px; border-radius:5px; font-weight:400; }
QPushButton#segment:checked { background:#d5d8d6; font-weight:600; }
QPushButton#segment:disabled { color:#aab1ae; }
QPushButton#iconButton { padding:2px; background:transparent; border-radius:5px; }
QPushButton#iconButton:hover { background:#edf3f1; }
QPushButton#compactSecondary { background:#f0f2f1; border:1px solid #dde3e0; border-radius:6px; padding:4px 10px; font-size:11px; font-weight:500; }
QPushButton#compactSecondary:hover { background:#e4e9e7; }
QPushButton#compactSecondary:disabled { color:#aab1ae; background:#f4f6f5; border-color:#e6e9e8; }
QPushButton#compactPrimary { background:#145e4f; color:white; border:0; border-radius:6px; padding:5px 12px; font-size:11px; font-weight:600; }
QPushButton#compactPrimary:hover { background:#1e6b5b; }
QPushButton#compactPrimary:disabled { color:#f8faf9; background:#a9c2bb; }
QPushButton#compactDanger { background:#ad3833; color:white; border:0; border-radius:6px; padding:5px 12px; font-size:11px; font-weight:600; }
QPushButton#compactDanger:hover { background:#972e29; }
QPushButton#toolbarPrimary, QPushButton#marketConnectButton, QPushButton#marketRecoverCustomSoundButton, QPushButton#marketUpgradeCustomSoundButton { background:#145e4f; color:white; border:0; border-radius:8px; padding:0 15px; font-size:12px; font-weight:600; }
QPushButton#toolbarPrimary:hover, QPushButton#marketConnectButton:hover, QPushButton#marketRecoverCustomSoundButton:hover, QPushButton#marketUpgradeCustomSoundButton:hover { background:#1e6b5b; }
QPushButton#toolbarPrimary:disabled, QPushButton#marketConnectButton:disabled, QPushButton#marketRecoverCustomSoundButton:disabled, QPushButton#marketUpgradeCustomSoundButton:disabled { color:#f8faf9; background:#a9c2bb; }
QPushButton#toolbarSecondary, QPushButton#marketDisconnectButton { background:white; color:#145e4f; border:1px solid #c5d8d2; border-radius:8px; padding:0 14px; font-size:12px; font-weight:600; }
QPushButton#toolbarSecondary:hover, QPushButton#marketDisconnectButton:hover { background:#edf3f1; border-color:#a9c6bd; }
QPushButton#toolbarSecondary:disabled, QPushButton#marketDisconnectButton:disabled { color:#aab1ae; background:#f4f6f5; border-color:#e6e9e8; }
QPushButton#toolbarSubtle { background:white; color:#1f2b2b; border:1px solid #dde3e0; border-radius:7px; padding:0 10px; font-size:11px; font-weight:500; }
QPushButton#toolbarSubtle:hover { background:#edf3f1; border-color:#c5d8d2; }
QPushButton#toolbarSubtle:disabled { color:#aab1ae; background:#f4f6f5; border-color:#e6e9e8; }
QComboBox#marketSortCombo { background:white; color:#1f2b2b; border:1px solid #dde3e0; border-radius:7px; padding:0 10px; font-size:11px; font-weight:500; }
QComboBox#marketSortCombo:hover { border-color:#c5d8d2; }
QComboBox#marketSortCombo::drop-down { border:0; width:20px; }
QComboBox#marketSortCombo QAbstractItemView { background:white; border:1px solid #dde3e0; selection-background-color:#edf3f1; selection-color:#145e4f; }
QPushButton#navTab, QPushButton#marketNavTab { background:transparent; color:#145e4f; border:0; border-radius:6px; padding:6px 12px; font-size:13px; font-weight:500; }
QPushButton#navTab:hover, QPushButton#marketNavTab:hover { background:#f2f6f4; }
QPushButton#navTab:checked, QPushButton#marketNavTab:checked { background:#edf3f1; font-weight:600; }
QPushButton#navTab:disabled, QPushButton#marketNavTab:disabled { color:#aab1ae; }
QCheckBox { spacing:9px; font-size:12px; }
QCheckBox:disabled { color:#a0a9a4; }
QCheckBox::indicator { width:16px; height:16px; border:1.5px solid #7b8d87; border-radius:4px; background:#ffffff; }
QCheckBox::indicator:hover { border-color:#145e4f; background:#f4faf7; }
QCheckBox::indicator:checked { background:#145e4f; border:1.5px solid #145e4f; image:none; }
QCheckBox::indicator:checked:hover { background:#1e6b5b; border-color:#1e6b5b; }
QCheckBox::indicator:disabled { background:#f1f3f2; border:1px solid #e4e8e6; }
QCheckBox::indicator:checked:disabled { background:#b3c7c1; border:1.5px solid #b3c7c1; }
QFrame#featureRow { background:transparent; }
QFrame#featureRow[selectable="true"]:hover { background:#f7faf9; }
QFrame#featureRow[selected="true"] { background:#f3f9f6; }
QScrollArea { border:0; }
QScrollBar:vertical { background:transparent; width:7px; margin:2px 0; }
QScrollBar::handle:vertical { background:#c9d0cc; min-height:30px; border-radius:3px; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height:0; }
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical { background:transparent; }
QMenu { background:white; border:1px solid #e1e6e3; padding:6px; }
QMenu::item { padding:8px 18px; border-radius:5px; }
QMenu::item:selected { background:#edf3f1; }
QDialog { background:#f5f7f7; }
'''

# Presentation metadata mirrors the Mac feature title / explanation / icon map.
FEATURES={
 'ftp':('FTP 传输','解锁原生 FTP 菜单与传输设置，支持自定义键发起 FTP 上传','transfer'),
 'native_english':('原生英文菜单','在相机语言菜单中增加 English，保留简体中文；关闭前先切回中文','layers'),
 'shutter':('关机快门帘','关机闭帘与静音模式联动','aperture'),
 'exposure':('灵活曝光','视频快门、光圈、ISO 独立控制','sliders'),
 'sound':('电子快门声音','解锁电子快门声音与音量选项','sound'),
 'fl23':('FL2／FL3 创意外观','新增独立 FL2／FL3、图标及完整说明；可与其他功能一起选择，保留简称','layers'),
 'creative_look_names':('创意外观中文名称','主列表和编号 1～6 显示完整名称，可独立启用','layers'),
 'custom_shutter_sound':('自定义快门声','十槽固定编号自定义快门声（含“默认”与槽位 1～10）；解锁自动启用「电子快门声音」，可单独关闭','waveform'),
 'cine_ei':('Cine EI／Cine EI快速','解锁视频 Cine EI／Cine EI快速、Base ISO 800/2500 双档满锁与「Base ISO切换」自定义键，开机自动挂载','sliders'),
 'pixel_shift':('位移多帧合成','开发与验证尚未完成，暂不开放','layers'),
 'dynamic_active':('动态增强防抖','开发与验证尚未完成，暂不开放','viewfinder'),
}

def label(text, role='body', wrap=True):
    w=QLabel(str(text)); w.setObjectName(role); w.setWordWrap(wrap)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Minimum)
    return w


def button(layout,text,callback,role='secondary',enabled=True):
    w=QPushButton(text); w.setObjectName(role); w.setEnabled(enabled)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(lambda _=False: callback()); layout.addWidget(w)
    if role in ('link','quiet') and isinstance(layout,QVBoxLayout):
        layout.setAlignment(w,Qt.AlignmentFlag.AlignLeft)
    return w


def panel(layout,kind='panel',padding=20,spacing=10):
    frame=QFrame(); frame.setObjectName(kind)
    frame.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
    box=QVBoxLayout(frame); box.setContentsMargins(padding,padding,padding,padding); box.setSpacing(spacing);box.setAlignment(Qt.AlignmentFlag.AlignTop)
    if layout is not None: layout.addWidget(frame)
    return frame,box


def line(layout):
    w=QFrame(); w.setObjectName('separator'); layout.addWidget(w); return w


def row(layout,spacing=10):
    box=QHBoxLayout(); box.setSpacing(spacing); layout.addLayout(box); return box


def column(layout,spacing=8,stretch=0):
    box=QVBoxLayout(); box.setSpacing(spacing);box.setAlignment(Qt.AlignmentFlag.AlignTop); layout.addLayout(box,stretch); return box


def pill(text): return label('✓  '+text,'pill',False)


class Segments(QFrame):
    def __init__(self,items,selected,callback,parent=None):
        super().__init__(parent); self.setObjectName('segments');self.setFixedHeight(30)
        self.buttons={}; box=QHBoxLayout(self);box.setContentsMargins(2,2,2,2);box.setSpacing(0)
        for value,title in items:
            b=button(box,title,lambda v=value:callback(v),'segment')
            b.setCheckable(True);self.buttons[value]=b
        self.select(selected)
    def select(self,value):
        for v,b in self.buttons.items(): b.setChecked(v==value)


def draw_symbol(p,kind,color,stroke=1.65,fill=None):
    """Draw an owned 24-unit vector glyph at the painter's current transform."""
    p.setPen(QPen(QColor(color),stroke,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    def ln(a,b,c,d):p.drawLine(QPointF(a,b),QPointF(c,d))
    def path(points,closed=False):
        q=QPainterPath(QPointF(*points[0]))
        for xy in points[1:]:q.lineTo(*xy)
        if closed:q.closeSubpath()
        p.drawPath(q)
    k=kind
    if k in ('check','success'):
        p.drawEllipse(QRectF(2,2,20,20));path([(7,12),(10.5,15.5),(17,8.5)])
    elif k=='transfer':
        path([(2,7),(7,2),(12,7)]);ln(7,2,7,22);path([(12,17),(17,22),(22,17)]);ln(17,2,17,22)
    elif k=='sliders':
        for y,x in [(5,8),(12,16),(19,9)]:
            ln(2,y,x-2.5,y);ln(x+2.5,y,22,y);p.drawRoundedRect(QRectF(x-2.5,y-2,5,4),1,1)
    elif k=='aperture':
        import math
        p.drawEllipse(QRectF(2,2,20,20))
        points=[(12+5*math.cos(i*math.pi/3),12+5*math.sin(i*math.pi/3)) for i in range(6)]
        path(points,True)
        for i,xy in enumerate(points):
            theta=(i+1)*math.pi/3;ln(*xy,12+9.5*math.cos(theta),12+9.5*math.sin(theta))
    elif k=='sound':
        path([(3,9),(7,9),(12,5),(12,19),(7,15),(3,15)],True)
        p.drawArc(QRectF(11,6,8,12),-65*16,130*16);p.drawArc(QRectF(10,2,14,20),-58*16,116*16)
    elif k=='layers':
        path([(2,8),(12,2),(22,8),(12,14)],True);path([(2,12),(12,18),(22,12)]);path([(2,16),(12,22),(22,16)])
    elif k=='viewfinder':
        for pts in [[(2,8),(2,2),(8,2)],[(16,2),(22,2),(22,8)],[(2,16),(2,22),(8,22)],[(16,22),(22,22),(22,16)]]:path(pts)
    elif k in ('power','battery'):
        if k=='power':
            p.drawArc(QRectF(3,3,18,18),130*16,280*16);ln(12,1,12,12)
        else:
            p.drawRoundedRect(QRectF(2,6,18,12),2,2);ln(22,10,22,14);ln(5,9,5,15);ln(9,9,9,15)
    elif k in ('warning','info'):
        if k=='warning':path([(12,2),(23,21),(1,21)],True)
        else:p.drawEllipse(QRectF(2,2,20,20))
        ln(12,8,12,13.5);p.drawPoint(QPointF(12,17))
    elif k=='camera':
        path([(2,7),(7,7),(9,4),(15,4),(17,7),(22,7),(22,20),(2,20)],True);p.drawEllipse(QRectF(8,9,8,8))
    elif k=='cable':
        p.drawRoundedRect(QRectF(8,5,8,9),2,2);ln(10,1,10,5);ln(14,1,14,5);ln(12,14,12,23)
    elif k=='play':
        p.drawEllipse(QRectF(2,2,20,20));path([(10,7),(17,12),(10,17)],True)
    elif k=='more':
        p.drawEllipse(QRectF(2,2,20,20))
        for x in (7,12,17):p.drawPoint(QPointF(x,12))
    elif k=='bubble':
        # Two speech bubbles: the tail has to be part of the outline, and the
        # front bubble hides the back one, exactly like the SF Symbol.
        def bubble(x,y,w,h,tail):
            q=QPainterPath();q.addRoundedRect(QRectF(x,y,w,h),3.2,3.2)
            t=QPainterPath(QPointF(*tail[0]));t.lineTo(*tail[1]);t.lineTo(*tail[2]);t.closeSubpath()
            return q.united(t)
        # SF's back tail is a short, wide wedge hanging off the bottom edge
        # (base ~3 units, tip ~4 units down); a long narrow spike reads as a
        # hollow V instead of the solid point the symbol shows.
        back=bubble(2,3,14.5,12.3,[(5.1,14.9),(8.3,14.9),(5.8,19.2)])
        # SF's front bubble is a touch shorter than the back one and sits a
        # little lower; matching that keeps the two-bubble read at 24pt.
        front=bubble(9.8,7.0,12.0,10.8,[(15.9,17.4),(18.4,17.4),(17.9,21.0)])
        p.drawPath(back)
        if fill is not None:
            p.save();p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(fill))
            p.drawPath(front);p.restore()
        p.drawPath(front)
    elif k=='plus':
        ln(12,3,12,21);ln(3,12,21,12)
    elif k=='photo':
        # photo.on.rectangle.angled: the tilted back frame only peeks out at
        # the top-left; the front frame is nearly as wide as the ink box and
        # is filled with the page colour so it hides the rest of the back.
        p.save();p.translate(9.6,9.6);p.rotate(-12.5)
        p.drawRoundedRect(QRectF(-5.75,-3.5,11.5,7.0),1.8,1.8)
        p.restore()
        front=QRectF(7.0,8.6,13.8,10.6)
        if fill is not None:
            p.save();p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(fill))
            p.drawRoundedRect(front,2.5,2.5);p.restore()
        p.drawRoundedRect(front,2.2,2.2)
        mountain=QPainterPath(QPointF(8.2,19.0))
        for xy in [(11.2,14.0),(13.5,16.3),(15.1,14.6),(19.6,19.0)]:
            mountain.lineTo(*xy)
        mountain.closeSubpath()
        p.save();p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(color))
        p.drawPath(mountain)
        p.drawEllipse(QRectF(11.1,10.7,2.6,2.6));p.restore()
    elif k=='paperplane':
        path([(3,5),(21,12),(3,19),(7,12)],True);ln(7,12,21,12)
    elif k=='paperplane.fill':
        # SF's paperplane.fill already points up-right and carries the fold
        # notch on the lower edge; a plain rotated triangle reads as a cursor.
        # The fold is a slit, so the two wings are drawn as separate triangles.
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(color))
        upper=QPainterPath(QPointF(3.2,10.2));upper.lineTo(22.2,3.3);upper.lineTo(18.8,13.6)
        upper.lineTo(3.2,11.9);upper.closeSubpath()
        lower=QPainterPath(QPointF(17.1,14.2));lower.lineTo(22.2,3.3);lower.lineTo(15.3,22.2)
        lower.lineTo(11.9,22.2);lower.lineTo(10.2,16.5);lower.closeSubpath()
        p.drawPath(upper);p.drawPath(lower)
    elif k=='record':
        # SF's record.circle fills the 25pt box with a 3pt ring and a 10pt
        # dot; the old 2pt ring and 6.8pt dot read as a hollow target.
        p.setPen(QPen(QColor(color),2.88,Qt.PenStyle.SolidLine))
        p.drawEllipse(QRectF(1.45,1.45,21.1,21.1))
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(color))
        p.drawEllipse(QRectF(7.2,7.2,9.6,9.6))
    elif k=='clock':
        p.drawEllipse(QRectF(3,3,18,18));ln(12,7,12,12);ln(12,12,16,14)
    elif k=='waveform':
        for x,y0,y1 in [(4,9,15),(8,5,19),(12,3,21),(16,6,18),(20,10,14)]:
            ln(x,y0,x,y1)
    elif k=='play_fill':
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(color))
        path([(7,5),(19,12),(7,19)],True)
    elif k=='stop_fill':
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(6,6,12,12),2,2)
    elif k=='bookmark':
        path([(6,3),(18,3),(18,21),(12,16.5),(6,21)],True)
    elif k=='bookmark.fill':
        p.setBrush(QColor(color))
        path([(6,3),(18,3),(18,21),(12,16.5),(6,21)],True)
    elif k=='pencil':
        path([(4,20),(5,15),(16,4),(20,8),(9,19)],True);ln(13.5,6.5,17.5,10.5)
    elif k=='trash':
        ln(4,6,20,6);ln(9,6,9,3.5);ln(15,6,15,3.5);ln(9,3.5,15,3.5)
        path([(6,6),(18,6),(17,20.5),(7,20.5)],True);ln(10,10,10,17);ln(14,10,14,17)
    elif k=='search':
        p.drawEllipse(QRectF(3.5,3.5,13,13));ln(14.5,14.5,20.5,20.5)
    elif k=='download':
        ln(12,3,12,15);path([(7.5,10.5),(12,15),(16.5,10.5)])
        path([(4,15),(4,20),(20,20),(20,15)])
    elif k=='upload':
        ln(12,15,12,3);path([(7.5,7.5),(12,3),(16.5,7.5)])
        path([(4,15),(4,20),(20,20),(20,15)])
    elif k=='scissors':
        p.drawEllipse(QRectF(3.2,4.2,5.6,5.6));p.drawEllipse(QRectF(3.2,14.2,5.6,5.6))
        ln(8.4,8.6,20.5,17.2);ln(8.4,15.4,20.5,6.8)
    else:
        p.drawRoundedRect(QRectF(3,3,18,18),3,3);ln(7,8,17,8);ln(7,12,17,12);ln(7,16,14,16)


class Symbol(QWidget):
    """Small owned line icons, drawn as vectors; no platform glyph/font dependency."""
    def __init__(self,kind,size=20,color=ACCENT,tile=False):
        super().__init__();self.kind=kind;self.color=color;self.tile=tile;self.setFixedSize(size,size)
        self.setAccessibleName(kind)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.tile:
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor('#f1f5f3'));p.drawRoundedRect(QRectF(self.rect()),8,8)
        margin=0 if self.kind in ('paperplane.fill','record') else (7 if self.tile else 1)
        p.translate(margin,margin);n=self.width()-2*margin;p.scale(n/24,n/24)
        draw_symbol(p,self.kind,self.color)
        p.end()


# Ink bounds (x, y, w, h) of each glyph inside the 24-unit grid.
SYMBOL_INK={'bubble':(2,3,20,18),'photo':(2,4,20,16)}


class SymbolInk(QWidget):
    """A Symbol drawn into an explicit ink box inside a wider layout slot.

    macOS SF Symbols carry their own side bearings: the 24pt feedback icon is a
    34x27 image inside a ~40pt slot, which is what puts the sheet title at
    x=73. The owned vectors sit on a 24-unit grid with about two units of
    padding, so matching that optical size needs an explicit ink box rather
    than a larger font size, which would thicken the stroke as well.
    """
    def __init__(self,kind,ink,slot,color=ACCENT,fill=None,parent=None):
        super().__init__(parent)
        self.kind=kind;self.color=color;self.ink=ink;self.fill=fill
        self.setFixedSize(*slot);self.setAccessibleName(kind)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x0,y0,w,h=SYMBOL_INK.get(self.kind,(0,0,24,24))
        sx,sy=self.ink[0]/w,self.ink[1]/h
        p.translate((self.width()-self.ink[0])/2-x0*sx,(self.height()-self.ink[1])/2-y0*sy)
        p.scale(sx,sy)
        draw_symbol(p,self.kind,self.color,1.65/((sx+sy)/2),self.fill)
        p.end()

def symbol_icon(kind,size=16,color=ACCENT,pad_right=0):
    widget=Symbol(kind,size,color)
    if not pad_right:
        return QIcon(widget.grab())
    # Qt puts the button icon flush against its label; macOS Label keeps a
    # wider gap, so the extra space travels inside the icon pixmap.
    pixmap=QPixmap(size+pad_right,size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter=QPainter(pixmap)
    painter.drawPixmap(0,0,widget.grab())
    painter.end()
    return QIcon(pixmap)

from PySide6.QtWidgets import QCheckBox, QStyle, QStyleOptionButton

class CheckBox(QCheckBox):
    def __init__(self, *args, selection_visual: str = 'selectable', **kwargs):
        super().__init__(*args, **kwargs)
        self.selection_visual = selection_visual
        if selection_visual == 'selectable':
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self,event):
        super().paintEvent(event)
        opt=QStyleOptionButton();self.initStyleOption(opt)
        r=self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator,opt,self)
        if not self.isEnabled() and self.selection_visual == 'satisfied_enabled':
            p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor('#eaf4f0'))
            p.drawRoundedRect(QRectF(r),4.5,4.5)
            p.setPen(QPen(QColor('#6b9b8c'),1.65,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            q=QPainterPath(QPointF(r.x()+3.5,r.y()+8.5));q.lineTo(r.x()+6.8,r.y()+11.8);q.lineTo(r.x()+12.5,r.y()+4.8);p.drawPath(q)
            p.end()
            return
        if self.isChecked():
            p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor('white'),1.65,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            q=QPainterPath(QPointF(r.x()+3.5,r.y()+8.5));q.lineTo(r.x()+6.8,r.y()+11.8);q.lineTo(r.x()+12.5,r.y()+4.8);p.drawPath(q)
            p.end()


class FeatureRowFrame(QFrame):
    """Cross-platform selectable feature row matching macOS FeatureListRowContainer."""

    def __init__(self, *, selectable: bool, selected: bool, checkbox: CheckBox, parent=None):
        super().__init__(parent)
        self._selectable = selectable
        self._checkbox = checkbox
        self.setObjectName('featureRow')
        self.setProperty('selectable', 'true' if selectable else 'false')
        self.setProperty('selected', 'true' if selected else 'false')
        if selectable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if self._selectable and event.button() == Qt.MouseButton.LeftButton and self._checkbox.isEnabled():
            child = self.childAt(event.position().toPoint())
            cur = child
            while cur is not None and cur is not self:
                if isinstance(cur, (QPushButton, QCheckBox)):
                    super().mouseReleaseEvent(event)
                    return
                cur = cur.parentWidget()
            self._checkbox.toggle()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _InstantTooltipBubble(QLabel):
    """Floating frameless dark-pill tooltip mirroring macOS HoverTooltipController."""

    _instance: '_InstantTooltipBubble | None' = None

    @classmethod
    def shared(cls) -> '_InstantTooltipBubble':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            'QLabel { background:#1f2b2b; color:white; border-radius:6px;'
            ' padding:5px 9px; font-size:11px; font-weight:500; }'
        )
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show_pending)
        self._pending_widget: QWidget | None = None
        self._pending_text: str = ''

    def schedule(self, widget: QWidget, text: str):
        clean = (text or '').strip()
        if not clean:
            self.hide_for(widget)
            return
        self._pending_widget = widget
        self._pending_text = clean
        delay = 30 if self.isVisible() else 120
        self._timer.start(delay)

    def hide_for(self, widget: QWidget | None = None):
        if widget is not None and self._pending_widget is not None and self._pending_widget is not widget:
            return
        self._timer.stop()
        self._pending_widget = None
        self.hide()

    def _show_pending(self):
        w = self._pending_widget
        if w is None or not w.isVisible():
            self.hide()
            return
        self.setText(self._pending_text)
        self.adjustSize()
        top_left = w.mapToGlobal(QPoint(0, 0))
        x = top_left.x() + (w.width() - self.width()) // 2
        y = top_left.y() - self.height() - 6
        screen = QApplication.screenAt(top_left) or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = max(avail.left() + 8, min(avail.right() - self.width() - 8, x))
            if y < avail.top() + 6:
                y = top_left.y() + w.height() + 6
        self.move(x, y)
        self.show()


class _InstantTooltipFilter(QObject):
    def __init__(self, target: QWidget):
        super().__init__(target)
        self._target = target

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.Type.Enter:
            _InstantTooltipBubble.shared().schedule(self._target, self._target.toolTip())
        elif et in (
            QEvent.Type.Leave,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Hide,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.Destroy,
        ):
            _InstantTooltipBubble.shared().hide_for(self._target)
        elif et == QEvent.Type.ToolTip:
            return True
        return False


def attach_tooltip(widget: QWidget, text: str) -> QWidget:
    """Attach an instant hover pill tooltip (still keeping widget.toolTip() for a11y/tests)."""
    widget.setToolTip(text)
    if not getattr(widget, '_instant_tooltip_filter', None):
        flt = _InstantTooltipFilter(widget)
        widget._instant_tooltip_filter = flt
        widget.installEventFilter(flt)
    return widget

from PySide6.QtCore import QTimer

class ActivityIndicator(QWidget):
    """Mac-style indeterminate activity; never implies a made-up percentage."""
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setFixedSize(28,28)
        self.setAccessibleName('正在处理')
        self.frame=0
        self.timer=QTimer(self);self.timer.setInterval(80);self.timer.timeout.connect(self.advance)
    def advance(self):
        self.frame=(self.frame+1)%12;self.update()
    def showEvent(self,event):
        super().showEvent(event);self.timer.start()
    def hideEvent(self,event):
        self.timer.stop();super().hideEvent(event)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(self.width()/2,self.height()/2)
        for i in range(12):
            c=QColor(ACCENT);c.setAlphaF(.16+.84*((i-self.frame)%12)/11)
            p.setPen(QPen(c,2.3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(0,-7),QPointF(0,-11));p.rotate(30)
        p.end()
