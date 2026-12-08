"""Characterize restart/reply failures without Minecraft or an AI process."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from monifactory_assistant.application.game import GameController
from monifactory_assistant.application.interface import InterfaceController
from monifactory_assistant.game.requests import CommandQueue
from monifactory_assistant.game.storage import Storage
from monifactory_assistant.persistence import atomic_json
from monifactory_assistant.providers.responses import split_actions


class LegacyRequestRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.now = 1000.0
        self.action = Mock()
        logger = patch("monifactory_assistant.application.interface.log", Mock())
        logger.start()
        self.addCleanup(logger.stop)
        clock = patch("monifactory_assistant.application.interface.time.time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def app(self):
        app = InterfaceController()
        app.bridge = SimpleNamespace(dir=self.folder, isolated=False)
        app.request_queue = CommandQueue(self.folder, clock=lambda: self.now)
        app.game = {"dimension": "minecraft:overworld"}
        app.root = SimpleNamespace(after=Mock())
        app.mod_request_n = app.mod_request_time = None
        app.question_ack = {}
        app.busy = False
        app.refresh, app.notify, app.start_question = Mock(), Mock(), Mock()
        app.on_voice = self.action
        return app

    def write(self, **changes):
        request = {"n": 1_000_000, "type": "action", "action": "voix", **changes}
        (self.folder / "demande_mod.json").write_text(json.dumps(request), encoding="utf-8")
        return request

    def test_legacy_action_is_not_replayed_after_a_quick_restart(self):
        self.write()
        self.app().check_mod_requests()
        self.now += 2
        self.app().check_mod_requests()
        self.action.assert_called_once()

    def test_question_ack_survives_restart_without_resubmitting(self):
        self.write(type="question", texte="Question de test")
        first = self.app()
        first.check_mod_requests()
        first.start_question.assert_called_once_with("Question de test", None, action_scope=None)
        restarted = self.app()
        restarted.check_mod_requests()
        restarted.start_question.assert_not_called()
        self.assertEqual(restarted.question_ack, {"n": 1_000_000, "etat": "acceptee"})

    def test_expired_legacy_file_cannot_replace_its_durable_question_ack(self):
        for busy in (False, True):
            with self.subTest(busy=busy):
                self.write(n=int(self.now * 1000), type="question", texte="Question de test")
                first = self.app()
                first.busy = busy
                first.check_mod_requests()
                expected = dict(first.question_ack)
                self.assertEqual(expected["etat"], "refusee" if busy else "acceptee")

                self.now += 46
                restarted = self.app()
                # The real App restores the durable acknowledgement before checking files.
                restarted.question_ack = dict(restarted.request_queue.last["question"])
                restarted.check_mod_requests()
                self.assertEqual(restarted.question_ack, expected)
                restarted.start_question.assert_not_called()

    def test_retry_uses_one_identity_across_legacy_and_durable_channels(self):
        request = self.write(requete="same-client-request")
        self.app().check_mod_requests()
        inbox = self.folder / "demandes"
        inbox.mkdir(exist_ok=True)
        (inbox / "retry.json").write_text(json.dumps(request), encoding="utf-8")
        self.app().check_mod_requests()
        self.action.assert_called_once()
        self.assertFalse(list(inbox.glob("*.json")))

    def test_legacy_waits_for_receipt_and_restores_prior_question_on_unlock(self):
        question = {"n": 999_000, "etat": "acceptee"}
        receipt = self.folder / "reponses_demandes.json"
        receipt.write_text(json.dumps({"q": {"n": 999_000, "question": question}}))
        self.write()
        read = Path.read_text

        def lock_receipt(path, *args, **kwargs):
            if path == receipt:
                raise PermissionError
            return read(path, *args, **kwargs)

        with patch.object(Path, "read_text", lock_receipt):
            app = self.app()
            app.check_mod_requests()
            self.action.assert_not_called()
        app.check_mod_requests()
        self.action.assert_called_once()
        self.assertEqual(app.question_ack, question)
        app.check_mod_requests()
        self.action.assert_called_once()

    def test_receipt_corruption_blocks_the_legacy_fallback_too(self):
        self.write()
        (self.folder / "reponses_demandes.json").write_text("{broken", encoding="utf-8")
        app = self.app()
        app.check_mod_requests()
        self.action.assert_not_called()
        self.assertIn("illisible", app.request_queue.error)

    def test_poll_retries_after_a_temporary_reservation_failure(self):
        queue = CommandQueue(self.folder, clock=lambda: self.now)
        request = {"requete": "retry", "n": 1_000_000, "type": "action", "action": "voix"}
        queue.inbox.mkdir()
        path = queue.inbox / "retry.json"
        path.write_text(json.dumps(request), encoding="utf-8")
        result = {"etat": "traitee", "message": "Action effectuée"}
        dispatch = Mock(return_value=result)

        with patch("monifactory_assistant.game.requests.atomic_json", side_effect=PermissionError):
            self.assertFalse(queue.poll(dispatch))
        dispatch.assert_not_called()
        self.assertTrue(path.exists())

        self.assertTrue(queue.poll(dispatch))
        dispatch.assert_called_once_with(request)
        self.assertEqual(
            json.loads(queue.receipt.read_text(encoding="utf-8"))["retry"],
            {"n": request["n"], **result},
        )
        self.assertFalse(path.exists())
        self.assertFalse(queue.poll(dispatch))
        dispatch.assert_called_once_with(request)

    def test_legacy_retries_after_a_temporary_reservation_failure(self):
        self.write()
        app = self.app()
        with patch("monifactory_assistant.game.requests.atomic_json", side_effect=OSError("full")):
            app.check_mod_requests()
        self.action.assert_not_called()
        app.check_mod_requests()
        self.action.assert_called_once()

    def test_lost_confirmation_does_not_replay_legacy_action(self):
        self.write()
        first = self.app()
        save = first.request_queue._save
        calls = 0

        def fail_confirmation(ident, row):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("confirmation interrupted")
            save(ident, row)

        with patch.object(first.request_queue, "_save", side_effect=fail_confirmation):
            first.check_mod_requests()
        self.action.assert_called_once()
        first.check_mod_requests()
        self.assertEqual(first.request_queue.last["etat"], "interrompue")
        self.app().check_mod_requests()
        self.action.assert_called_once()

    def test_crash_after_reservation_leaves_legacy_action_uncertain(self):
        self.write()
        first = self.app()
        first.dispatch_queued_request = Mock(side_effect=SystemExit("process stopped"))
        with self.assertRaises(SystemExit):
            first.check_mod_requests()
        restarted = self.app()
        restarted.check_mod_requests()
        self.action.assert_not_called()
        self.assertEqual(restarted.request_queue.last["etat"], "interrompue")

    def test_busy_legacy_question_is_not_submitted_when_busy_clears(self):
        self.write(type="question", texte="Question de test")
        first = self.app()
        first.busy = True
        first.check_mod_requests()
        restarted = self.app()
        restarted.check_mod_requests()
        first.start_question.assert_not_called()
        restarted.start_question.assert_not_called()
        self.assertEqual(restarted.question_ack, {"n": 1_000_000, "etat": "refusee"})

    def test_legacy_fallback_keeps_world_checks_and_ignores_old_project_field(self):
        # An older mod still names its project: the field no longer binds anything.
        self.write(projet="previous-project")
        app = self.app()
        app.check_mod_requests()
        self.action.assert_called_once()
        self.assertEqual(app.request_queue.last["etat"], "traitee")
        self.write(n=1_000_001, dimension_envoi="minecraft:the_nether")
        app = self.app()
        app.check_mod_requests()
        self.action.assert_called_once()
        self.assertEqual(app.request_queue.last["etat"], "refusee")
        self.write(n=1_000_002, session_monde="previous-session")
        isolated = self.app()
        isolated.bridge.isolated = True
        isolated.bridge.scope = object()
        isolated.bridge.scope_valid = Mock(return_value=True)
        isolated.bridge.accepts = Mock(return_value=False)
        isolated.check_mod_requests()
        self.action.assert_called_once()

    def test_expired_legacy_request_is_not_executed(self):
        self.write(n=900_000)
        self.app().check_mod_requests()
        self.action.assert_not_called()

    def test_malformed_legacy_document_is_skipped_once_then_recovers(self):
        path = self.folder / "demande_mod.json"
        documents = [
            None,
            [],
            "invalid",
            {},
            {"n": True},
            {"n": "1000000"},
            {"n": 1000000.5},
            {"n": -1},
            {"n": 2**53},
            {"n": 10**400},
        ]
        for document in documents:
            with self.subTest(document=document):
                path.write_text(json.dumps(document), encoding="utf-8")
                app = self.app()
                with patch(
                    "monifactory_assistant.application.interface.json.loads", wraps=json.loads
                ) as reader:
                    app.check_mod_requests()
                    app.check_mod_requests()
                    self.assertEqual(reader.call_count, 1)
                self.action.assert_not_called()
                self.assertEqual(app.root.after.call_count, 2)
        self.write(n=1_000_000)
        # Guarantee a new timestamp independently of filesystem precision.
        modified = app.mod_request_time + 1
        os.utime(path, (modified, modified))
        app.check_mod_requests()
        self.action.assert_called_once()

    def test_integral_legacy_float_has_same_identity_as_integer_on_restart(self):
        self.write(n=1_000_000.0)
        self.app().check_mod_requests()
        self.write(n=1_000_000)
        self.app().check_mod_requests()
        self.action.assert_called_once()

    def test_temporary_legacy_read_failure_is_retried(self):
        self.write()
        app = self.app()
        with patch.object(Path, "read_text", side_effect=PermissionError("temporarily locked")):
            app.check_mod_requests()
        self.assertIsNone(app.mod_request_time)
        self.action.assert_not_called()
        app.check_mod_requests()
        self.action.assert_called_once()

    def test_old_project_request_is_refused_without_blocking_later_requests(self):
        app = self.app()
        inbox = self.folder / "demandes"
        inbox.mkdir()
        old = {
            "requete": "old-project",
            "n": 1_000_000,
            "type": "projet",
            "projet": "previous-project",
            "token": "old-token",
        }
        valid = {"requete": "later", "n": 1_000_001, "type": "action", "action": "voix"}
        (inbox / "1.json").write_text(json.dumps(old), encoding="utf-8")
        (inbox / "2.json").write_text(json.dumps(valid), encoding="utf-8")
        self.assertTrue(
            app.request_queue.poll(app.dispatch_queued_request, app.restore_request_reply)
        )
        self.action.assert_called_once()
        self.assertEqual(app.request_queue.rows["old-project"]["etat"], "refusee")
        self.assertIn("Fonction retirée", app.request_queue.rows["old-project"]["message"])
        self.assertFalse(list(inbox.glob("*.json")))

    def test_extreme_durable_number_does_not_block_a_valid_request(self):
        app = self.app()
        inbox = self.folder / "demandes"
        inbox.mkdir()
        for index, number in enumerate((-1, 2**53, 10**400)):
            (inbox / f"{index}.json").write_text(
                json.dumps({"requete": f"invalid-{index}", "n": number}), encoding="utf-8"
            )
        (inbox / "valid.json").write_text(
            json.dumps({"requete": "valid", "n": 1_000_000, "type": "action", "action": "voix"}),
            encoding="utf-8",
        )
        app.check_mod_requests()
        self.action.assert_called_once()
        self.assertEqual(len(list(inbox.glob("*.invalide"))), 3)
        self.assertFalse(list(inbox.glob("*.json")))

    def test_extreme_receipt_number_blocks_without_dispatch(self):
        self.write()
        (self.folder / "reponses_demandes.json").write_text(
            json.dumps({"invalid": {"n": 10**400, "etat": "traitee"}}), encoding="utf-8"
        )
        app = self.app()
        app.check_mod_requests()
        self.action.assert_not_called()
        self.assertFalse(app.request_queue.valid)


class DurableQueueRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.queue = CommandQueue(self.folder, clock=lambda: 1000)
        self.queue.inbox.mkdir()
        self.dispatch = Mock(return_value={"etat": "traitee"})

    def put(self, ident, n=1_000_000):
        path = self.queue.inbox / (ident + ".json")
        path.write_text(json.dumps({"requete": ident, "n": n}))
        return path

    def test_locked_file_does_not_block_others_even_across_poll_limit(self):
        locked = [self.put(str(i)) for i in range(8)]
        ready = self.put("ready")
        read = Path.read_text

        def read_unlocked(path, *args, **kwargs):
            if path in locked:
                raise PermissionError
            return read(path, *args, **kwargs)

        with patch.object(Path, "read_text", read_unlocked):
            self.queue.poll(self.dispatch)
            self.queue.poll(self.dispatch)
        self.dispatch.assert_called_once_with({"requete": "ready", "n": 1_000_000})
        self.assertFalse(ready.exists())
        self.assertTrue(all(path.exists() for path in locked))
        self.queue.poll(self.dispatch)
        self.assertEqual(self.dispatch.call_count, 9)

    def test_locked_file_does_not_delay_a_readable_neighbour(self):
        locked = self.put("a")
        ready = self.put("b")
        read = Path.read_text

        def lock_first(path, *args, **kwargs):
            if path == locked:
                raise PermissionError
            return read(path, *args, **kwargs)

        with patch.object(Path, "read_text", lock_first):
            self.assertTrue(self.queue.poll(self.dispatch))
        self.dispatch.assert_called_once_with({"requete": "b", "n": 1_000_000})
        self.assertFalse(ready.exists())
        self.assertTrue(locked.exists())
        self.assertEqual(self.queue.pending, 1)
        self.assertTrue(self.queue.error)

    def test_poll_reloads_locked_history_before_processing_duplicates(self):
        self.put("done")
        self.queue.poll(self.dispatch)
        duplicate = self.put("done")
        with patch.object(Path, "read_text", side_effect=PermissionError):
            queue = CommandQueue(self.folder, clock=lambda: 1000)
            self.assertFalse(queue.poll(self.dispatch))
        self.assertTrue(queue.poll(self.dispatch))
        self.assertFalse(duplicate.exists())
        self.dispatch.assert_called_once()
        self.assertEqual(queue.last["etat"], "traitee")

    def test_interrupted_receipt_must_be_saved_before_removal(self):
        path = self.put("action")

        def reserve_only(target, rows, **kwargs):
            if rows["action"]["etat"] != "traitement":
                raise PermissionError
            atomic_json(target, rows, **kwargs)

        with patch("monifactory_assistant.game.requests.atomic_json", side_effect=reserve_only):
            for _ in range(3):
                self.assertFalse(self.queue.poll(self.dispatch))
                self.assertTrue(path.exists())
            self.assertEqual(
                json.loads(self.queue.receipt.read_text())["action"]["etat"], "traitement"
            )
        self.assertTrue(self.queue.poll(self.dispatch))
        self.assertFalse(path.exists())
        self.assertEqual(
            json.loads(self.queue.receipt.read_text(encoding="utf-8"))["action"]["etat"],
            "interrompue",
        )
        self.dispatch.assert_called_once()

    def test_expired_receipt_must_be_saved_before_removal(self):
        path = self.put("old", 950_000)
        with patch("monifactory_assistant.game.requests.atomic_json", side_effect=PermissionError):
            for _ in range(2):
                self.assertFalse(self.queue.poll(self.dispatch))
                self.assertTrue(path.exists())
        self.assertTrue(self.queue.poll(self.dispatch))
        self.assertFalse(path.exists())
        self.assertEqual(
            json.loads(self.queue.receipt.read_text(encoding="utf-8"))["old"]["etat"], "expiree"
        )
        self.dispatch.assert_not_called()


class StructuredActionsTests(unittest.TestCase):
    def test_scalar_action_json_keeps_the_answer_without_actions(self):
        for value in ("null", "true", "42", '"invalid"'):
            with self.subTest(value=value):
                self.assertEqual(
                    split_actions("Réponse utile.<actions>" + value + "</actions>"),
                    ("Réponse utile.", []),
                )

    def test_object_list_and_malformed_json_preserve_the_existing_contract(self):
        action = {"type": "voix", "active": False}
        for value in (action, [None, action, 12]):
            self.assertEqual(
                split_actions("Réponse.<actions>" + json.dumps(value) + "</actions>"),
                ("Réponse.", [action]),
            )
        with patch("monifactory_assistant.providers.responses.log"):
            self.assertEqual(split_actions("Réponse.<actions>{broken"), ("Réponse.", []))


class ForgetChestDimensionTests(unittest.TestCase):
    def setUp(self):
        self.app = GameController()
        self.overworld, self.nether = "minecraft:overworld", "minecraft:the_nether"
        self.rows = [
            {
                "cle": dimension + "|1|2|3",
                "dimension": dimension,
                "x": 1,
                "y": 2,
                "z": 3,
                "bloc": "minecraft:chest",
            }
            for dimension in (self.nether, self.overworld)
        ]
        self.app.storage = Storage(self.rows)
        self.app.game = {"dimension": self.overworld, "x": 0, "y": 2, "z": 3}
        self.app.forgotten_keys = set()
        self.app.send_command, self.app.notify = Mock(), Mock()

    def test_coordinates_use_explicit_or_current_dimension(self):
        for dimension in (None, self.overworld, self.nether):
            with self.subTest(dimension=dimension):
                self.app.send_command.reset_mock()
                self.app.action_oublier_coffre({"x": 1, "y": 2, "z": 3, "dimension": dimension})
                self.app.send_command.assert_called_once_with(
                    "oublier_coffres", cles=[(dimension or self.overworld) + "|1|2|3"]
                )

    def test_unknown_dimension_never_guesses_from_coordinates(self):
        self.app.game = None
        self.app.action_oublier_coffre({"x": 1, "y": 2, "z": 3})
        self.app.send_command.assert_not_called()
        self.app.action_oublier_coffre({"x": 1, "y": 2, "z": 3, "dimension": self.overworld})
        self.app.send_command.assert_called_once_with(
            "oublier_coffres", cles=[self.overworld + "|1|2|3"]
        )

    def test_nearby_and_double_chest_keep_the_existing_selection(self):
        self.rows[1]["jumeau"] = [2, 3]
        other_half = {
            **self.rows[1],
            "cle": self.overworld + "|2|2|3",
            "x": 2,
            "nom": "Large Chest",
            "jumeau": [1, 3],
        }
        self.rows.append(other_half)
        self.app.action_oublier_coffre({"proche": True})
        self.app.send_command.assert_called_once_with(
            "oublier_coffres", cles=[self.overworld + "|1|2|3", self.overworld + "|2|2|3"]
        )


if __name__ == "__main__":
    unittest.main()
