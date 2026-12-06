"""Delivery failure/restart/consent regressions using synthetic reports only."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import zipfile

from a6700_unlock import feedback
from a6700_unlock.feedback_delivery import FailureDelivery

REPORT=dict(mode='operation_failure',operation_id='11111111-1111-4111-8111-111111111111',
            status='error',action='inspect',transaction_status='error',error_code='unknown',stage_id='connect',events=[])


class Response:
    status=201
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self):return b'{"status":"received"}'


class DeliveryTests(unittest.TestCase):
    def archive(self):
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:z.writestr('report.json',json.dumps({'operation_id':REPORT['operation_id']}))
        return out.getvalue()

    def test_json_and_zip_survive_restart_and_use_exact_saved_id_token_and_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[];now=[1000];archive_bytes=self.archive()
            def unavailable(req,timeout):
                calls.append(req)
                raise urllib.error.HTTPError(req.full_url,429,'budget',{},io.BytesIO(b'{"error":{"code":"daily_budget_exceeded"}}'))
            def send(job,archive):
                return feedback.upload_feedback(job['report'],state_dir=tmp,opener=unavailable,failure_archive=archive)
            queue=FailureDelivery(tmp,send,clock=lambda:now[0]);key=queue.submit(REPORT,archive_bytes,automatic=True)
            self.assertTrue(queue.process_one())
            self.assertIn('今日反馈接收额度已满',queue.snapshot()['message'])
            self.assertFalse(queue.process_one())
            queue.submit(dict(REPORT, operation_id='22222222-2222-4222-8222-222222222222'),None,automatic=True)
            self.assertFalse(queue.process_one())  # Pause the entire backlog, not just one ID.
            self.assertEqual(len(calls),1)
            # This test continues with only the original report.
            for p in (Path(tmp)/'feedback-outbox').glob('*.json'):
                if p.stem != key:p.unlink()
            body,token=calls[0].data,calls[0].headers['X-delete-token']
            self.assertTrue((Path(tmp)/'feedback-outbox'/(key+'.zip')).exists())
            now[0]=86461
            def received(req,timeout):calls.append(req);return Response()
            recovered=FailureDelivery(tmp,lambda job,archive:feedback.upload_feedback(job['report'],state_dir=tmp,
                opener=received,failure_archive=archive),clock=lambda:now[0])
            self.assertTrue(recovered.process_one())
            self.assertEqual(calls[1].data,body);self.assertEqual(calls[1].headers['X-delete-token'],token)
            self.assertEqual(calls[2].data,archive_bytes)
            self.assertEqual(recovered.snapshot()['pending_count'],0)

    def test_partial_json_receipt_keeps_zip_and_retries_without_new_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            now=[0];calls=[];fail=[True]
            def opener(req,timeout):
                calls.append(req)
                if req.full_url.endswith('/artifact') and fail[0]:raise TimeoutError()
                return Response()
            def send(job,archive):return feedback.upload_feedback(job['report'],state_dir=tmp,opener=opener,failure_archive=archive)
            queue=FailureDelivery(tmp,send,clock=lambda:now[0]);queue.submit(REPORT,self.archive(),automatic=True)
            with patch('a6700_unlock.feedback.time.sleep'):queue.process_one()
            self.assertEqual(queue.snapshot()['status'],'partial')
            before=len(calls);now[0]=121;fail[0]=False
            queue.process_one()
            self.assertEqual(len(calls),before+1)
            self.assertTrue(calls[-1].full_url.endswith('/artifact'))
            self.assertEqual(queue.snapshot()['status'],'received')

    def test_attachment_permanent_errors_stop_but_rate_limit_honors_server_delay(self):
        for status,code,delay in [(409,'artifact_conflict',0),(410,'feedback_expired',0),
                                  (429,'rate_limited',1800),(429,None,1800)]:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                now=[1000];calls=[]
                def opener(req,timeout):
                    calls.append(req)
                    if req.full_url.endswith('/artifact'):
                        raise urllib.error.HTTPError(req.full_url,status,'synthetic',
                            {'Retry-After':str(delay)},io.BytesIO(
                                json.dumps({'error':{'code':code}}).encode() if code else b'<html>Rate limited</html>'))
                    return Response()
                queue=FailureDelivery(tmp,lambda job,archive:feedback.upload_feedback(
                    job['report'],state_dir=tmp,opener=opener,failure_archive=archive),clock=lambda:now[0])
                key=queue.submit(REPORT,self.archive(),automatic=True);queue.process_one()
                job=json.loads((Path(tmp)/'feedback-outbox'/(key+'.json')).read_text(encoding='utf-8'))
                if status==429:
                    self.assertGreaterEqual(job['next_at'],2800)
                    queue.submit(dict(REPORT,operation_id='22222222-2222-4222-8222-222222222222'),None,automatic=True)
                    now[0]=1200;self.assertFalse(queue.process_one())
                else:
                    self.assertIsNone(job['next_at'])
                self.assertTrue((Path(tmp)/'feedback-outbox'/(key+'.zip')).exists())

    def test_attachment_reuses_acknowledged_feedback_after_client_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = [1000]
            archive = self.archive()
            calls = []

            def opener(request, timeout):
                calls.append(request)
                if request.full_url.endswith('/artifact') and now[0] == 1000:
                    raise urllib.error.HTTPError(request.full_url, 503, 'temporary', {}, io.BytesIO(b'{}'))
                return Response()

            def send(job, data):
                return feedback.upload_feedback(job['report'], state_dir=tmp, opener=opener, failure_archive=data)

            queue = FailureDelivery(tmp, send, clock=lambda: now[0])
            with patch.object(feedback, '__version__', '0.5.4'):
                queue.submit(REPORT, archive, automatic=True)
                self.assertTrue(queue.process_one())
            self.assertEqual(queue.snapshot()['status'], 'partial')
            original = calls[-1]
            self.assertTrue(original.full_url.endswith('/artifact'))

            now[0] += 200
            reloaded = FailureDelivery(tmp, send, clock=lambda: now[0])
            with patch.object(feedback, '__version__', '0.5.5.dev1'):
                self.assertTrue(reloaded.process_one())
            self.assertEqual(len(calls), 3)
            self.assertEqual(calls[-1].full_url, original.full_url)
            self.assertEqual(calls[-1].headers['X-delete-token'], original.headers['X-delete-token'])
            self.assertEqual(calls[-1].data, archive)
            self.assertEqual(reloaded.snapshot()['pending_count'], 0)

    def test_opt_out_pauses_automatic_but_manual_consent_still_sends(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[];queue=FailureDelivery(tmp,lambda *args:calls.append(1) or dict(status='received'))
            queue.submit(REPORT,self.archive(),automatic=True)
            feedback.set_auto_failure_enabled(Path(tmp),False)
            self.assertFalse(queue.process_one());self.assertEqual(calls,[])
            key=queue.submit(REPORT,self.archive(),automatic=False)
            self.assertEqual(queue.deliver(key)['status'],'received');self.assertEqual(calls,[1])

    def test_archive_tampering_never_uploads_and_remains_exportable(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[];queue=FailureDelivery(tmp,lambda *args:calls.append(1))
            key=queue.submit(REPORT,self.archive(),automatic=True)
            (Path(tmp)/'feedback-outbox'/(key+'.zip')).write_bytes(b'bad')
            queue.process_one();self.assertEqual(calls,[])
            self.assertEqual(queue.snapshot()['status'],'local_error');self.assertFalse(queue.process_one())

    def test_legacy_pending_reuses_bytes_and_respects_opt_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def refused(req,timeout):
                calls.append(req)
                raise urllib.error.HTTPError(req.full_url,429,'limited',{},io.BytesIO(b'{"error":{"code":"rate_limited"}}'))
            feedback.upload_feedback(REPORT,state_dir=tmp,opener=refused)
            def received(req,timeout):calls.append(req);return Response()
            queue=FailureDelivery(tmp,lambda job,archive:feedback.retry_saved_feedback(job['legacy_record'],tmp,opener=received))
            feedback.set_auto_failure_enabled(Path(tmp),False);queue.adopt_legacy_pending()
            self.assertEqual(queue.snapshot()['pending_count'],0)
            feedback.set_auto_failure_enabled(Path(tmp),True);queue.adopt_legacy_pending()
            self.assertEqual(queue.snapshot()['pending_count'],1)
            self.assertTrue(queue.process_one())
            self.assertEqual(calls[0].data,calls[1].data)
            self.assertEqual(calls[0].headers['X-delete-token'],calls[1].headers['X-delete-token'])
            self.assertIn('摘要已补传',queue.snapshot()['message'])

    def test_legacy_pending_with_changed_digest_is_never_transmitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            def refused(req,timeout):raise urllib.error.HTTPError(req.full_url,429,'limited',{},io.BytesIO(b'{}'))
            feedback.upload_feedback(REPORT,state_dir=tmp,opener=refused)
            p=next((Path(tmp)/'feedback-pending').glob('*.json'))
            saved=json.loads(p.read_text(encoding='utf-8'));saved['payload']['description']='modified';p.write_text(json.dumps(saved),encoding='utf-8')
            with patch('urllib.request.urlopen') as network:
                with self.assertRaises(ValueError):feedback.retry_saved_feedback(p.stem,tmp)
            network.assert_not_called()

    def test_windows_default_and_old_misplaced_pending_are_both_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            current=Path(tmp)/'Local/a6700-unlock';home=Path(tmp)/'User'
            old=home/'Library/Application Support/a6700-unlock'
            def refused(req,timeout):raise urllib.error.HTTPError(req.full_url,429,'limited',{},io.BytesIO(b'{}'))
            feedback.upload_feedback(REPORT,state_dir=old,opener=refused)
            with patch('a6700_unlock.feedback_delivery.sys.platform','win32'),\
                    patch('a6700_unlock.host_io.sys.platform','win32'),\
                    patch.dict('os.environ',{'LOCALAPPDATA':str(current.parent)}),\
                    patch('pathlib.Path.home',return_value=home):
                self.assertEqual(feedback.default_state_dir(),current)
                queue=FailureDelivery(current,lambda job,archive:feedback.retry_saved_feedback(
                    job['legacy_record'],queue.legacy_state(job),opener=lambda *args,**kw:Response()))
                queue.adopt_legacy_pending();self.assertEqual(queue.snapshot()['pending_count'],1)
                self.assertTrue(queue.process_one())
                self.assertFalse(list((old/'feedback-pending').glob('*.json')))
                self.assertEqual(len(list((old/'feedback-sent').glob('*.json'))),1)

    def test_expired_job_and_full_queue_do_not_send_or_discard_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            now=[0];calls=[];queue=FailureDelivery(tmp,lambda *args:calls.append(1),clock=lambda:now[0])
            queue.submit(REPORT,self.archive(),automatic=True);now[0]=31*86400
            queue.process_one();self.assertEqual(calls,[]);self.assertEqual(queue.snapshot()['status'],'expired')
            with patch('a6700_unlock.feedback_delivery.MAX_REPORTS',1):
                with self.assertRaises(ValueError):queue.submit(dict(REPORT,operation_id='22222222-2222-4222-8222-222222222222'),None,automatic=True)

    def test_transient_unexpected_failure_retries_but_permanent_http_error_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            now=[0];calls=[]
            def send(*args):
                calls.append(1)
                if len(calls)==1:raise RuntimeError('synthetic transport worker failure')
                return dict(status='error',http_status=400,error='报告格式不符合接收要求。')
            queue=FailureDelivery(tmp,send,clock=lambda:now[0]);queue.submit(REPORT,self.archive(),automatic=True)
            queue.process_one();self.assertEqual(queue.snapshot()['status'],'unknown')
            now[0]=121;queue.process_one();now[0]=86400
            self.assertFalse(queue.process_one());self.assertEqual(len(calls),2)


if __name__=='__main__':unittest.main()
