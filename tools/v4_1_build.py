import os,shutil,glob,random,json,collections
SRC='data/collect/v4_1';BASE='data/v4';OUT='data/v4_1'
assert not os.path.exists(OUT)
shutil.copytree(BASE,OUT,ignore=shutil.ignore_patterns('*.cache'))
groups=collections.defaultdict(list)
for f in sorted(glob.glob(SRC+'/images/*.jpg')):
    s=os.path.basename(f)[:-4]; g='zero' if '_zero_' in s else ('dentball' if '_dentball_' in s else 'ball')
    groups[g].append(s)
random.seed(0);split={}
for g,L in groups.items():
    L=L[:];random.shuffle(L)
    for s in L[:3]: split[s]='test'
    for s in L[3:5]: split[s]='val'
    for s in L[5:]: split[s]='train'
cnt=collections.Counter()
for s,sp in split.items():
    reps=3 if sp=='train' else 1
    for r in range(reps):
        n=s if r==0 else f'{s}_x{r}'
        shutil.copy(f'{SRC}/images/{s}.jpg',f'{OUT}/images/{sp}/{n}.jpg')
        shutil.copy(f'{SRC}/labels/{s}.txt',f'{OUT}/labels/{sp}/{n}.txt')
        cnt[sp]+=1
y=open(f'{OUT}/data.yaml').read().replace('data/v4','data/v4_1');open(f'{OUT}/data.yaml','w').write(y)
json.dump({'base':'data/v4','added_from':SRC,'split':split,'files_added':cnt},open(f'{OUT}/counts_v4_1.json','w'),indent=1)
print(dict(cnt),{sp:len(os.listdir(f'{OUT}/images/{sp}')) for sp in ['train','val','test']})
print(open(f'{OUT}/data.yaml').read())
