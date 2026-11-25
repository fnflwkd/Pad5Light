"""Touch-click zones matching Studio 1.42.0; no polling or device I/O."""
CLICK_SOURCES={'Touchpad':24,'터치패드 좌측 클릭':32,'터치패드 우측 클릭':33}

class TouchClick:
    def __init__(self):self.reset()
    def reset(self):self.contact=False;self.zone=None;self.held=None;self.down=False
    def update(self,raw):
        if raw is None:return self.down,self.held
        if len(raw)!=64 or raw[0]!=1:self.reset();return False,None
        touching=not bool(raw[33]&128)
        x=raw[34]|((raw[35]&15)<<8);y=(raw[35]>>4)|(raw[36]<<4)
        touching=touching and x<=1919 and y<=1079
        if touching and not self.contact:
            self.zone=32 if x<800 else 33 if x>1118 else None
        self.contact=touching
        self.down=bool(raw[10]&2)
        if not self.down:self.held=None
        elif self.held is None and touching:self.held=self.zone
        return self.down,self.held
