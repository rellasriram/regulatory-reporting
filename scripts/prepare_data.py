"""Restore the bundled public MDRM snapshot and optionally cache the encoder."""
import argparse
import gzip
import hashlib
import shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--models',action='store_true',help='Download/cache all-MiniLM-L6-v2 from Hugging Face.');args=parser.parse_args()
source=ROOT/'data/public/mdrm_snapshot.csv.gz';target=ROOT/'preview/MDRM/MDRM_CSV.csv'
if not target.exists():
    target.parent.mkdir(parents=True,exist_ok=True)
    with gzip.open(source,'rb') as compressed,target.open('wb') as output:shutil.copyfileobj(compressed,output)
expected=(ROOT/'data/public/mdrm_snapshot.sha256').read_text().split()[0]
if hashlib.sha256(target.read_bytes()).hexdigest()!=expected:raise SystemExit('MDRM checksum mismatch. Restore the bundled snapshot before continuing.')
print('Public MDRM snapshot restored and checksum verified.')
if args.models:
    from sentence_transformers import SentenceTransformer
    from y9c_review.document_model import MODEL_NAME, MODEL_REVISION
    SentenceTransformer(MODEL_NAME, revision=MODEL_REVISION)
    print('MiniLM encoder cached.')
