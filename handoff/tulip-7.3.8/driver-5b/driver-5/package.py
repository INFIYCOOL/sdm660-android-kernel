from pathlib import Path
import subprocess as sp
import shutil, tempfile, os, sys

here = Path(__file__).resolve().parent
os.chdir(here)
root = Path(os.environ.get('TULIP_PORT', here.parents[3])).resolve()
os.environ['GIT_CEILING_DIRECTORIES'] = str(here)
os.environ['GIT_CONFIG_NOSYSTEM'] = '1'
os.environ['GIT_CONFIG_GLOBAL'] = '/dev/null'
def diff(old, new):
    r = sp.run(['git','diff','--no-index','--no-prefix','--no-ext-diff','--no-renames',old,new],stdout=sp.PIPE)
    assert r.returncode == 1
    lines=[]
    for line in r.stdout.splitlines(keepends=True):
        if line.startswith((b'diff --git ',b'--- ',b'+++ ')):
            if line.startswith(b'diff --git '):
                left,right=line.rstrip().split()[2:]
                name=right.split(b'/',1)[1]
                line=b'diff --git a/'+name+b' b/'+name+b'\n'
            else:
                line=line.replace((old+'/').encode(),b'a/').replace((new+'/').encode(),b'b/')
        lines.append(line)
    return b''.join(lines)

def apply(cwd, data, reverse=False):
    args=['git','-c','core.whitespace=-space-before-tab' if cwd.name!='linux' else 'core.whitespace=space-before-tab','apply','--whitespace=error-all']+(['--reverse'] if reverse else [])
    sp.run(args,input=data,cwd=cwd,check=True)

def files(tree):
    return {f.relative_to(tree):f.read_bytes() for f in tree.rglob('*') if f.is_file()}

inner=diff('kernel-base','kernel-work')
# Indexes for the two misc context fragments would not identify upstream blobs.
inner=b''.join(l for l in inner.splitlines(keepends=True) if not l.startswith(b'index '))
inner=inner.replace(b'\n \n',b'\n\n')
# A nested patch includes tabbed context required by git apply.
Path('work/patches/0018-misc-tulip-qseecom.patch').write_bytes(inner)
with tempfile.TemporaryDirectory(dir=here) as temp:
    test=Path(temp)/'linux'
    shutil.copytree('kernel-base',test)
    apply(test,inner)
    assert files(test)==files(Path('kernel-work'))
    apply(test,inner,True)
    assert files(test)==files(Path('kernel-base'))
    print('kernel patch applied and reversed on saved SCM and patch-0002 misc context')
    for revision in ['be1a910','cba306f']:
        old=Path(temp)/revision
        shutil.copytree('base',old)
        if revision!='be1a910':
            for name in ['compat/tulip/qseecom-abi.h','compat/tulip/qseecom-modfd.h','tests/tulip-qseecom-abi.c']:
                (old/name).write_bytes(sp.check_output(['git','--no-optional-locks','show',revision+':'+name],cwd=root))
        original=files(old)
        data=diff(str(old.relative_to(here)),'work')
        apply(old,data)
        assert files(old)==files(Path('work'))
        apply(old,data,True)
        assert files(old)==original
        out=Path(sys.argv[1]+'-from-'+revision+'.patch')
        out.write_bytes(data)
        print(out,len(data),'bytes, forward/reverse verified')
