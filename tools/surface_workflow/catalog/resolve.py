"""Print a complete surface.request.v2 from a pinned local recipe. This command writes no candidate."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from surface_workflow.catalog import resolve
from surface_workflow.jobs import read, require, sha, encode


def compose_request(folder, expected_sha256, target, file, expected_project_sha256, branch, generation=0):
    edit=resolve(folder,expected_sha256,target)
    file=Path(file)
    require(file.is_absolute() and file.suffix.lower()==".blend" and not str(file).startswith("\\\\")
            and file.resolve()==file and sha(file)==expected_project_sha256,"unexpected target project")
    return dict(schema="surface.request.v2",source=str(file),expected_sha256=expected_project_sha256,
                branch=branch,generation=generation,object=target["object"],slot=target["slot"],
                expected_material=None,edit=edit)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",type=Path,required=True)
    parser.add_argument("--expected-sha256",required=True)
    parser.add_argument("--target",type=Path,required=True)
    parser.add_argument("--file",type=Path,required=True)
    parser.add_argument("--expected-project-sha256",required=True)
    parser.add_argument("--branch",required=True)
    parser.add_argument("--generation",type=int,default=0)
    args=parser.parse_args()
    sys.stdout.buffer.write(encode(compose_request(args.bundle,args.expected_sha256,read(args.target),args.file,
                                                   args.expected_project_sha256,args.branch,args.generation)))
