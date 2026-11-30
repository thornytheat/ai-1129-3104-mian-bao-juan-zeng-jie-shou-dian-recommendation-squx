import json

from bakeryrelay.cli import main


def test_cli_json_success(capsys):
    assert main(['search','primary'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['results']
    assert 'D-15' in result['audit']['selection_order']


def test_cli_unknown_case_is_an_error(capsys):
    assert main(['search','absent'])==2
    captured=capsys.readouterr()
    assert json.loads(captured.err)['code']=='OPERATION_FAILED'
    assert captured.out==''


def test_cli_evaluate(capsys):
    assert main(['evaluate','--cutoff','3'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['cutoff']==3
    assert result['judged']==2


def test_cli_custom_request_does_not_mutate_samples(capsys,tmp_path):
    import bakeryrelay.settings as settings
    payload=settings.case_records()[0]['request']; payload['top_k']=1
    path=tmp_path/'request.json'
    path.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    assert main(['inspect',str(path)])==0
    result=json.loads(capsys.readouterr().out)
    assert len(result['results'])==1
    assert settings.case_records()[0]['request']['top_k']>1


def test_cli_quota_stage(capsys,tmp_path):
    import bakeryrelay.settings as settings
    payload=json.loads(json.dumps(settings.case_records()[0]['request'],ensure_ascii=False))
    payload['criteria']['clearance_quota']=2
    path=tmp_path/'quota_request.json'
    path.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    assert main(['inspect',str(path),'--stage','quota'])==0
    body=json.loads(capsys.readouterr().out)
    assert body['enabled'] is True
    assert len(body['admitted'])==2
    assert body['ledger_after']['remaining']==0
