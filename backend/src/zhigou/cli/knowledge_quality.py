"""Run with python -m zhigou.cli.knowledge_quality; failures return exit 1."""
import argparse
import json
from pathlib import Path
from zhigou.domain.knowledge_quality import DEFAULT_CASES,run


def main():
    parser=argparse.ArgumentParser(description='智购知识固定回归集；不测真实用户准确率')
    parser.add_argument('--cases',type=Path,default=DEFAULT_CASES)
    parser.add_argument('--output',type=Path,default=Path('work/knowledge-quality-report.json'))
    args=parser.parse_args();report=run(args.cases)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f"Fixed regression: {report['passed']}/{report['total']}; report: {args.output}")
    return 0 if report['passed']==report['total'] else 1


if __name__=='__main__':raise SystemExit(main())
