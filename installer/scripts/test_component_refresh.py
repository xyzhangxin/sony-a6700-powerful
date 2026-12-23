"""Run one unchanged Go test binary against eight offline signed feed revisions."""
import base64, hashlib, json, os, re, subprocess, tarfile, tempfile, time
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from build_packages import INSTALLER as installer
from sign_components import DOMAIN, replace_rules

def main():
    key=Ed25519PrivateKey.generate()
    pub=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()
    source=installer/'internal/assets/online.go'
    archive=installer/'internal/assets/bundle.tar.gz'
    with tempfile.TemporaryDirectory() as folder:
        scratch=Path(folder)
        # Overlay in go test only. No test trust root in the packaged application.
        overlay=scratch/'overlay.json'
        overlay.write_text(json.dumps({'Replace':{str(source):str(scratch/'online.go')}}))
        (scratch/'online.go').write_text(re.sub(r'const releaseKey = ".*"',f'const releaseKey = "{pub}"',source.read_text()))
        with tarfile.open(archive) as tf:
            current=json.load(tf.extractfile('powerbox/compatibility.json'))
            cp=json.load(tf.extractfile('legacy/fl23/recipe.json'))['cp_units']
        old=json.loads(json.dumps(current))
        old['variants']=[]
        old['slots']=old['slots'][:1]
        old['settings']['pairs']=[]
        old['settings']['allowed']['sound']=['on']
        old['carriers']=[v for v in old['carriers'] if v['code']!=10024]
        bad=json.loads(json.dumps(current))
        bad['settings']['pairs'][0]['saved']=['electronic-only']
        # Synthetic, never shipped: preserve a second combination absent from the seed.
        extra=json.loads(json.dumps(current))
        extra['settings']['pairs'].append(dict(feature='sound',current='off',shadow='off',
                                              saved=['on','off'],unrelated=False))
        without_menu=json.loads(json.dumps(current))
        del without_menu['variants'][0]['retain_menu']
        # Match the Go synthetic fixture, never a user's camera data.
        hashes=[]
        for i,spec in enumerate(cp):
            data=bytearray(spec['bytes'])
            for ed in spec['edits']:
                b=bytes.fromhex(ed['disabled'])
                data[ed['offset']:ed['offset']+len(b)]=b
            if not i:
                data[0]^=1
            hashes.append(hashlib.sha256(data).hexdigest())
        added_cp=json.loads(json.dumps(current))
        added_cp['variants'][0]['retain_cp'].append(dict(first=hashes[0],second=hashes[1],id='synthetic-cp'))
        bad_cp=json.loads(json.dumps(added_cp))
        bad_cp['variants'][0]['retain_cp'][-1]['second']='*'
        def pack(policy):
            return replace_rules(archive.read_bytes(),json.dumps(policy,sort_keys=True,separators=(',',':')).encode())
        assert pack(current)==archive.read_bytes()
        now=int(time.time())
        for rev,blob in enumerate((pack(old),pack(current),pack(bad),pack(extra),pack(without_menu),pack(current),pack(added_cp),pack(bad_cp)),1):
            sha=hashlib.sha256(blob).hexdigest()
            body=json.dumps(dict(host='pba-1.1.0',model='ILCE-6700',firmware='2.00',revision=rev,
                                 issued=now,expires=now+900,bytes=len(blob),sha256=sha,core=10102),separators=(',',':')).encode()
            (scratch/f'index{rev}.bin').write_bytes(key.sign(DOMAIN+body)+body)
            (scratch/(sha+'.tar.gz')).write_bytes(blob)
        env=dict(os.environ,PBA_TEST_FEEDS=folder,PWD=str(installer))
        subprocess.run(['go','test','-overlay',str(overlay),'-count=1','-v','-run','TestSignedRuleRefresh','./internal/migrator'],cwd=installer,env=env,check=True)

if __name__=='__main__':main()
