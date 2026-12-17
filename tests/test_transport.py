import json
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import monifactory_assistant.providers as ai_provider
from monifactory_assistant.game.world_scope import WorldScope
from monifactory_assistant.providers import codex
from monifactory_assistant.providers.codex_transport import PersistentCodex, RpcError
from monifactory_assistant.providers.session import Conversation

FAKE = r"""
import json,sys,os,time
assert 'sandbox_mode="read-only"' in sys.argv
assert 'approval_policy="never"' in sys.argv
assert 'OPENAI_API_KEY' not in os.environ
root=os.path.dirname(__file__)
with open(root+'/startup.json','w') as f:json.dump(sys.argv[1:],f)
count=0
held=None

def emit(value):print(json.dumps(value),flush=True)
for raw in sys.stdin:
 m=json.loads(raw)
 with open(root+'/requests.jsonl','a') as f:f.write(json.dumps(m)+'\n')
 method=m.get('method');p=m.get('params',{});ident=m.get('id')
 if method=='initialized':continue
 if method=='initialize':result={}
 elif method in ('thread/start','thread/resume'):
  assert p['sandbox']=='read-only' and p['approvalPolicy']=='never'
  assert p['baseInstructions']=='rules'
  if p.get('threadId')=='missing':
   emit({'id':ident,'error':{'code':-1,'message':'session introuvable'}});continue
  if p.get('threadId')=='desktop-owned':
   emit({'id':ident,'error':{'code':-1,'message':'thread desktop-owned already has an active writer'}});continue
  count+=1
  result={'thread':{'id':p.get('threadId') or 'thread-'+str(count)},'sandbox':{'type':'readOnly'},'approvalPolicy':'never'}
 elif method=='turn/start':
  assert p['sandboxPolicy']['type']=='readOnly' and p['approvalPolicy']=='never'
  text=p['input'][0]['text'];tid=p['threadId'];turn='turn-'+str(ident)
  emit({'id':ident,'result':{'turn':{'id':turn}}})
  if text=='mcp-confirmation':
   emit({'id':'confirm','method':'mcpServer/elicitation/request','params':{'threadId':tid}})
   reply=json.loads(sys.stdin.readline())
   assert reply['id']=='confirm' and 'error' in reply and 'result' not in reply
  if text=='timeout':time.sleep(10);continue
  if text=='card-timeout':continue
  if text=='discussion-held':
   held=(tid,turn)
   continue
  if text=='disconnect':sys.exit(0)
  emit({'method':'item/started','params':{'threadId':tid,'turnId':turn,'item':{'id':'comment','type':'agentMessage','phase':'commentary'}}})
  emit({'method':'item/agentMessage/delta','params':{'threadId':tid,'turnId':turn,'itemId':'comment','delta':'Never speak this'}})
  emit({'method':'item/started','params':{'threadId':tid,'turnId':turn,'item':{'id':'final','type':'agentMessage','phase':'final_answer'}}})
  emit({'method':'item/agentMessage/delta','params':{'threadId':tid,'turnId':turn,'itemId':'final','delta':'hello'}})
  emit({'method':'item/completed','params':{'threadId':tid,'turnId':turn,'item':{'id':'final','type':'agentMessage','phase':'final_answer','text':'hello'}}})
  emit({'method':'turn/completed','params':{'threadId':tid,'turn':{'id':turn,'status':'failed' if text=='failure' else 'completed','error':{'message':'quota'} if text=='failure' else None}}})
  continue
 elif method=='thread/unsubscribe' and held:
  tid,turn=held
  emit({'method':'item/completed','params':{'threadId':tid,'turnId':turn,'item':{'id':'final','type':'agentMessage','text':'discussion'}}})
  emit({'method':'turn/completed','params':{'threadId':tid,'turn':{'id':turn,'status':'completed'}}})
  held=None
  result={}
 else:result={}
 if ident is not None:emit({'id':ident,'result':result})
"""


class PersistentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.exe = self.root / "codex"
        self.exe.write_text("#!" + sys.executable + "\n" + FAKE)
        self.exe.chmod(0o755)
        self.client = PersistentCodex()
        self.addCleanup(self.client.close)
        self.env = patch.dict(
            os.environ, {"CODEX_BIN": str(self.exe), "OPENAI_API_KEY": "do-not-inherit"}
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def call(self, text="ok", session=None, **kwargs):
        return self.client.run(
            text, session, self.root, "test-model", instructions="rules", **kwargs
        )

    def requests(self):
        return [
            json.loads(line) for line in (self.root / "requests.jsonl").read_text().splitlines()
        ]

    def test_same_process_same_loaded_thread_and_no_repeated_instructions(self):
        answer, session = self.call()
        self.assertEqual(self.call(session=session), ("hello", session))
        rows = self.requests()
        self.assertEqual(self.client.starts, 1)
        self.assertEqual(sum(r.get("method") == "thread/start" for r in rows), 1)
        self.assertEqual(sum(r.get("method") == "thread/resume" for r in rows), 0)
        self.assertTrue(
            all(
                "rules" not in r["params"]["input"][0]["text"]
                for r in rows
                if r.get("method") == "turn/start"
            )
        )

    def test_restart_resumes_saved_thread(self):
        _, session = self.call()
        self.client.close()
        self.assertEqual(self.call(session=session), ("hello", session))
        self.assertEqual(self.client.starts, 2)
        self.assertEqual(sum(r.get("method") == "thread/resume" for r in self.requests()), 1)

    def test_codex_keeps_user_tool_settings_on_start_resume_and_card(self):
        _, session = self.call()
        self.client.close()
        self.call(session=session)
        self.call(ephemeral=True)
        args = json.loads((self.root / "startup.json").read_text())
        tool_settings = (
            "mcp_servers",
            "features.apps",
            "features.plugins",
            "features.remote_plugin",
        )
        self.assertFalse(any(arg.startswith(tool_settings) for arg in args))
        rows = self.requests()
        self.assertNotIn("config/read", [row["method"] for row in rows])
        threads = [row for row in rows if row["method"] in ("thread/start", "thread/resume")]
        self.assertEqual(
            [row["method"] for row in threads], ["thread/start", "thread/resume", "thread/start"]
        )
        for row in threads:
            config = row["params"]["config"]
            self.assertFalse(any(key.startswith(tool_settings) for key in config))
            self.assertNotIn("features", config)
            self.assertEqual(config["project_doc_max_bytes"], 0)
            self.assertEqual(config["notify"], [])

    def test_mcp_confirmation_is_not_granted_by_the_game(self):
        self.assertEqual(self.call("mcp-confirmation", timeout=5)[0], "hello")

    def test_failure_preview_is_not_spoken_or_reported_as_success(self):
        preview = []
        spoken = []
        with self.assertRaisesRegex(RuntimeError, "quota"):
            self.call("failure", on_preview=preview.append, on_text=spoken.append)
        self.assertEqual(spoken, [])
        self.assertIn("hello", preview)
        self.assertNotIn("Never speak this", preview)
        self.assertEqual(self.client.metrics[-1]["status"], "failed")

    def test_failed_turn_resumes_only_in_the_same_scope_on_the_app_server_wire(self):
        self.enterContext(patch.multiple(codex, HERE=self.root, CLIENT=self.client))
        self.enterContext(patch.object(ai_provider, "CONFIG", {"provider": "codex"}))
        self.enterContext(patch.object(codex, "instructions", return_value="rules"))
        self.enterContext(patch("monifactory_assistant.providers.session.log"))
        scope = WorldScope("monde A", "connexion", "dimension")
        other_world = WorldScope("monde B", scope.session, scope.dimension)
        chat = Conversation(self.root)
        with self.assertRaisesRegex(RuntimeError, "quota"):
            chat.ask("failure", scope=scope)
        failed_ident = chat.impl.session_id
        self.client.close()

        restored = Conversation(self.root)
        restored.prepare(other_world)
        self.assertEqual(self.client.starts, 1)
        self.assertEqual(restored.ask("Même portée", scope=scope), "hello")
        self.assertEqual(restored.ask("Autre monde", scope=other_world), "hello")
        rows = self.requests()
        self.assertEqual(
            [r["params"]["threadId"] for r in rows if r["method"] == "thread/resume"],
            [failed_ident],
        )
        turns = [r["params"] for r in rows if r["method"] == "turn/start"]
        self.assertEqual(
            [turn["input"][0]["text"] for turn in turns],
            ["failure", "Même portée", "Autre monde"],
        )
        self.assertEqual([turn["threadId"] for turn in turns[:2]], [failed_ident, failed_ident])
        self.assertNotEqual(turns[2]["threadId"], failed_ident)
        self.assertEqual(sum(r["method"] == "thread/start" for r in rows), 2)

    def test_completed_answer_is_spoken_once(self):
        preview = []
        spoken = []
        self.call(on_preview=preview.append, on_text=spoken.append)
        self.assertEqual(spoken, ["hello"])
        self.assertIn("hello", preview)

    def test_disconnect_does_not_replay_request(self):
        with self.assertRaisesRegex(RuntimeError, "interrompue"):
            self.call("disconnect")
        self.assertEqual(sum(r.get("method") == "turn/start" for r in self.requests()), 1)
        self.assertEqual(self.client.starts, 1)

    def test_missing_session_is_not_silently_replaced(self):
        with self.assertRaisesRegex(RpcError, "introuvable"):
            self.call(session="missing")
        self.assertFalse(
            any(r.get("method") in ("thread/start", "turn/start") for r in self.requests())
        )

    def test_desktop_writer_keeps_session_without_fork_or_submitting_question(self):
        with self.assertRaisesRegex(RpcError, "panneau de suivi en lecture seule"):
            self.call(session="desktop-owned")
        methods = [r.get("method") for r in self.requests()]
        self.assertEqual(methods.count("thread/resume"), 1)
        for method in ("thread/fork", "thread/start", "turn/start"):
            self.assertNotIn(method, methods)

    def test_timeout_kills_process_without_duplicate(self):
        with self.assertRaises(TimeoutError):
            self.call("timeout", timeout=0.2)
        self.assertIsNone(self.client.proc)
        self.assertEqual(sum(r.get("method") == "turn/start" for r in self.requests()), 1)

    def held_discussion(self, pool, spoken):
        submitted = threading.Event()
        request = self.client.request

        def observe(method, params, **kwargs):
            result = request(method, params, **kwargs)
            if method == "turn/start" and params["input"][0]["text"] == "discussion-held":
                submitted.set()
            return result

        self.enterContext(patch.object(self.client, "request", side_effect=observe))
        discussion = pool.submit(self.call, "discussion-held", on_text=spoken.append, timeout=8)
        self.assertTrue(submitted.wait(4))
        return discussion

    def test_expiring_item_card_preserves_concurrent_discussion_and_next_turn(self):
        spoken = []
        with ThreadPoolExecutor() as pool:
            discussion = self.held_discussion(pool, spoken)
            with self.assertRaises(TimeoutError):
                self.call("card-timeout", ephemeral=True, timeout=0.5)
            answer, thread = discussion.result(timeout=5)
        self.assertEqual((answer, spoken), ("discussion", ["discussion"]))
        self.assertEqual(self.call(session=thread), ("hello", thread))
        self.assertEqual(self.client.starts, 1)
        turns = [row["params"] for row in self.requests() if row.get("method") == "turn/start"]
        self.assertEqual(
            [t["input"][0]["text"] for t in turns], ["discussion-held", "card-timeout", "ok"]
        )
        self.assertNotEqual(turns[0]["threadId"], turns[1]["threadId"])
        interrupts = [
            row["params"] for row in self.requests() if row.get("method") == "turn/interrupt"
        ]
        self.assertEqual([row["threadId"] for row in interrupts], [turns[1]["threadId"]])

    def test_shared_process_exit_fails_both_turns_without_replaying(self):
        spoken = []
        with ThreadPoolExecutor() as pool:
            discussion = self.held_discussion(pool, spoken)
            with self.assertRaises(RuntimeError):
                self.call("disconnect", ephemeral=True)
            with self.assertRaises(RuntimeError):
                discussion.result(timeout=6)
        self.assertEqual(spoken, [])
        self.assertEqual(self.call()[0], "hello")
        self.assertEqual(self.client.starts, 2)
        self.assertEqual(
            [
                row["params"]["input"][0]["text"]
                for row in self.requests()
                if row.get("method") == "turn/start"
            ],
            ["discussion-held", "disconnect", "ok"],
        )

    def test_ephemeral_card_thread_is_unloaded(self):
        self.call(ephemeral=True)
        rows = self.requests()
        self.assertTrue(
            next(r for r in rows if r.get("method") == "thread/start")["params"]["ephemeral"]
        )
        self.assertTrue(any(r.get("method") == "thread/unsubscribe" for r in rows))
        self.assertEqual(self.client.loaded, {})

    def test_waiting_for_busy_thread_does_not_kill_its_running_turn(self):
        _, session = self.call()
        turn_lock = self.client.thread_locks[session]
        turn_lock.acquire()
        try:
            with self.assertRaisesRegex(TimeoutError, "déjà en cours"):
                self.call(session=session, timeout=0.02)
            self.assertIsNotNone(self.client.proc)
            self.assertIsNone(self.client.proc.poll())
            self.assertEqual(sum(r.get("method") == "turn/start" for r in self.requests()), 1)
        finally:
            turn_lock.release()
        self.assertEqual(self.call(session=session), ("hello", session))
        self.assertEqual(self.client.starts, 1)

    def test_stream_callback_failure_stops_turn_without_replaying(self):
        def broken_preview(_):
            raise ValueError("display unavailable")

        with self.assertRaisesRegex(ValueError, "display unavailable"):
            self.call(on_preview=broken_preview)
        self.assertIsNone(self.client.proc)
        self.assertEqual(sum(r.get("method") == "turn/start" for r in self.requests()), 1)
        self.assertEqual(self.client.listeners, {})

    def test_completed_callback_failure_keeps_idle_connection(self):
        def broken_voice(_):
            raise ValueError("voice unavailable")

        with self.assertRaisesRegex(ValueError, "voice unavailable"):
            self.call(on_text=broken_voice)
        self.assertIsNotNone(self.client.proc)
        self.assertIsNone(self.client.proc.poll())
        self.assertEqual(self.client.listeners, {})

    def test_metrics_have_no_message_contents(self):
        path = self.root / "timings.json"
        self.call("secret test question", metrics_path=path)
        text = path.read_text()
        self.assertNotIn("secret", text)
        self.assertIn("total_s", text)
        self.assertIn("ouverte", self.client.status())


if __name__ == "__main__":
    unittest.main()
