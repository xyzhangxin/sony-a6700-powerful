"""One reviewed private read command; the published query allowlist stays fixed."""
from full_restore_session import send_literal
from darwin_runtime_session import decode_state

def query_state(device):
    send_literal(device,b'oem darwin');info=[]
    for _ in range(3):
        response=bytes(device.read(0x81,64,timeout=15000));tag,body=response[:4],response[4:]
        if tag==b'INFO':info.append(body.decode('ascii'))
        elif tag==b'OKAY':return decode_state(dict(info=info,okay=body.decode('ascii')))
        elif tag==b'FAIL':raise RuntimeError('Fixed read-only Darwin query rejected: '+body.decode(errors='replace'))
        else:raise ValueError('Invalid fixed Darwin response')
    raise ValueError('Fixed Darwin response budget exceeded; no resend')
