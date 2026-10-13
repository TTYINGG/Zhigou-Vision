from zhigou.domain.knowledge_quality import run,evaluate


def test_independent_golden_questions_pass_and_report_has_explicit_scope():
    report=run()
    assert report['total']>=40
    assert report['passed']==report['total'],[r for r in report['results'] if not r['passed']]
    assert {'scene','owned','excluded','ambiguity','equipment','availability'}<=report['categories'].keys()
    assert report['source_hash'] and report['dataset_hash']
    assert '真实顾客' in report['scope']


def test_quality_runner_reports_failures_instead_of_always_claiming_success():
    case={'id':'deliberately-wrong','category':'scene','query':'水果沙拉','scene':'tomato_eggs'}
    report=evaluate([case],[],[],[])
    assert report['passed']==0 and report['results'][0]['failures'][0]['field']=='scene'
