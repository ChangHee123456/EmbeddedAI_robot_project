import os,shutil,glob,random,json,collections
SRC='data/collect/v4_2';BASE='data/v4_1';OUT='data/v4_2'
assert not os.path.exists(OUT)
shutil.copytree(BASE,OUT,ignore=shutil.ignore_patterns('*.cache'))
groups=collections.defaultdict(list)
for f in sorted(glob.glob(SRC+'/images/*.jpg')):
    s=os.path.basename(f)[:-4]
    g='zero_nocap' if '_zero_nocap_' in s else ('yellow_nocap' if '_yellow_nocap_' in s else 'labeldmg')
    groups[g].append(s)
random.seed(0);split={}
for g,L in groups.items():
    L=L[:];random.shuffle(L)
    for s in L[:2]: split[s]='test'
    for s in L[2:3]: split[s]='val'
    for s in L[3:]: split[s]='train'
cnt=collections.Counter()
for s,sp in split.items():
    for r in range(3 if sp=='train' else 1):
        n=s if r==0 else f'{s}_x{r}'
        shutil.copy(f'{SRC}/images/{s}.jpg',f'{OUT}/images/{sp}/{n}.jpg')
        shutil.copy(f'{SRC}/labels/{s}.txt',f'{OUT}/labels/{sp}/{n}.txt')
        cnt[sp]+=1
y=open(f'{OUT}/data.yaml').read().replace('data/v4_1','data/v4_2');open(f'{OUT}/data.yaml','w').write(y)
json.dump({'base':BASE,'added_from':SRC,'split':split,'files_added':cnt},open(f'{OUT}/counts_v4_2.json','w'),indent=1)
print(dict(cnt),{sp:len(os.listdir(f'{OUT}/images/{sp}')) for sp in ['train','val','test']});print(y)
