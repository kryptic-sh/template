import contextlib
import importlib.util
import io
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_SPEC = importlib.util.spec_from_file_location(
    "sync_agents", Path(__file__).with_name("sync-agents.py")
)
sync = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sync)

START = "<!-- org-rules:start -->"
END = "<!-- org-rules:end -->"
BLOCK = "new rule — one\nnew rule two\n"
WRAPPED = f"{START}\n{BLOCK}{END}\n"


class SyncAgentsTest(unittest.TestCase):
    def assert_fence_followed(self, name, fenced):
        """A file with this closed fence is valid, and a later example stays one."""
        with self.subTest(name, then="appended"):
            repo = self.repo(f"{name}-plain", fenced)
            self.assertEqual(self.run_sync(repo)[0], 0)
            self.assertEqual(self.content(repo), fenced + "\n" + WRAPPED)
        with self.subTest(name, then="a fenced example"):
            content = f"{fenced}\n```\n{START}\nold\n{END}\n```\n"
            repo = self.repo(f"{name}-example", content)
            status, _, err = self.run_sync(repo)
            self.assertEqual(status, 2)
            self.assertIn("is in a code fence", err)
            self.assertEqual(self.content(repo), content)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.template = self.root / "template.md"
        self.template.write_bytes(f"# T\n\n{WRAPPED}\ntail\n".encode())

    def repo(self, name, content=None):
        repo = self.root / name
        (repo / ".git").mkdir(parents=True)
        if content is not None:
            (repo / "AGENTS.md").write_bytes(content.encode())
        return repo

    def run_sync(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = sync.main([str(a) for a in args], template=self.template)
        return status, out.getvalue(), err.getvalue()

    def symlink(self, link, target):
        try:
            os.symlink(target, link)
        except OSError as error:
            self.skipTest(f"cannot make a symlink: {error}")

    def content(self, repo):
        return (repo / "AGENTS.md").read_bytes().decode()

    def assert_refused(self, content, message):
        repo = self.repo("bad", content)
        status, _, err = self.run_sync(repo)
        self.assertEqual(status, 2)
        self.assertIn(message, err)
        self.assertEqual(self.content(repo), content)

    def test_only_the_text_between_the_markers_is_replaced(self):
        before = "# Title  \n\nkept — \t\n\n" + START + "\n"
        after = END + "\n\n## This project\n\nno newline at the end"
        repo = self.repo("a", before + "old rule\n" + after)
        status, out, _ = self.run_sync(repo)
        self.assertEqual(status, 0)
        self.assertEqual(self.content(repo), before + BLOCK + after)
        self.assertIn("updated", out)

    def test_a_file_with_crlf_endings_gets_the_block_in_crlf(self):
        before = f"# Title\r\n\r\n{START}\r\n"
        after = f"{END}\r\nkept\r\n"
        repo = self.repo("a", before + "old\r\n" + after)
        self.run_sync(repo)
        block = BLOCK.replace("\n", "\r\n")
        self.assertEqual(self.content(repo), before + block + after)
        self.assertEqual(self.run_sync("--check", repo)[0], 0)

    def test_the_block_is_appended_to_a_file_without_markers(self):
        for name, existing, gap in [
            ("newline", "# Title\n", "\n"),
            ("blank", "# Title\n\n", ""),
            ("unterminated", "# Title", "\n\n"),
            ("empty", "", ""),
        ]:
            with self.subTest(name):
                repo = self.repo(name, existing)
                self.assertEqual(self.run_sync(repo)[0], 0)
                self.assertEqual(self.content(repo), existing + gap + WRAPPED)

    def test_a_missing_file_is_created(self):
        repo = self.repo("shiny")
        self.assertEqual(self.run_sync(repo)[0], 0)
        self.assertEqual(
            self.content(repo),
            "# Repository instructions\n\n"
            "kryptic-sh/shiny: see README.md.\n\n" + WRAPPED,
        )

    def test_a_second_run_changes_nothing(self):
        repo = self.repo("a")
        self.run_sync(repo)
        first = self.content(repo)
        status, out, _ = self.run_sync(repo)
        self.assertEqual((status, out, self.content(repo)), (0, "", first))

    def test_check_lists_what_differs_and_writes_nothing(self):
        current = self.repo("current", "# T\n\n" + WRAPPED)
        stale_text = f"# T\n\n{START}\nold\n{END}\n"
        stale = self.repo("stale", stale_text)
        missing = self.repo("missing")
        status, out, _ = self.run_sync("--check", current, stale, missing)
        self.assertEqual(status, 1)
        self.assertEqual(out, f"differs: {stale}\ndiffers: {missing}\n")
        self.assertEqual(self.content(stale), stale_text)
        self.assertFalse((missing / "AGENTS.md").exists())

    def test_check_passes_when_nothing_differs(self):
        repo = self.repo("current", "# T\n\n" + WRAPPED)
        self.assertEqual(self.run_sync("--check", repo)[:2], (0, ""))

    def test_a_start_marker_without_an_end_is_refused(self):
        self.assert_refused(f"# T\n{START}\nrule\n", f"{START} without {END}")

    def test_an_end_marker_without_a_start_is_refused(self):
        self.assert_refused(f"# T\nrule\n{END}\n", f"{END} without {START}")

    def test_a_repeated_start_marker_is_refused(self):
        self.assert_refused(
            f"{START}\n{START}\n{END}\n", f"{START} is repeated"
        )

    def test_a_repeated_end_marker_is_refused(self):
        self.assert_refused(f"{START}\n{END}\n{END}\n", f"{END} is repeated")

    def test_reversed_markers_are_refused(self):
        self.assert_refused(f"{END}\nrule\n{START}\n", "comes before")

    def test_a_path_that_is_not_a_directory_is_refused(self):
        file = self.root / "file"
        file.write_bytes(b"x")
        for path in (file, self.root / "absent"):
            with self.subTest(path.name):
                status, _, err = self.run_sync(path)
                self.assertEqual(status, 2)
                self.assertIn("not a directory", err)
        self.assertFalse((self.root / "absent").exists())

    def test_one_refusal_stops_every_write(self):
        good = self.repo("good")
        bad = self.repo("bad", f"{START}\n")
        self.assertEqual(self.run_sync(good, bad)[0], 2)
        self.assertFalse((good / "AGENTS.md").exists())

    def test_check_lists_differences_beside_a_refusal(self):
        stale = self.repo("stale", f"{START}\nold\n{END}\n")
        bad = self.repo("bad", f"{START}\n")
        status, out, err = self.run_sync("--check", bad, stale)
        self.assertEqual((status, out), (2, f"differs: {stale}\n"))
        self.assertIn(str(bad), err)

    def test_a_failed_write_leaves_the_file_and_is_reported(self):
        broken = self.repo("broken", "# T\n")
        fine = self.repo("fine", "# T\n")
        real_replace = os.replace

        def replace(source, target):
            if Path(target).parent.name == "broken":
                raise OSError("disk full")
            real_replace(source, target)

        with mock.patch.object(sync.os, "replace", replace):
            status, out, err = self.run_sync(broken, fine)
        self.assertEqual((status, out), (2, f"updated: {fine}\n"))
        self.assertIn(f"{broken}: disk full", err)
        self.assertEqual(self.content(broken), "# T\n")
        self.assertEqual(sorted(os.listdir(broken)), [".git", "AGENTS.md"])
        self.assertIn(BLOCK, self.content(fine))

    def test_a_symlinked_file_stays_a_symlink(self):
        repo = self.repo("a")
        (repo / "real.md").write_bytes(b"# T\n")
        self.symlink(repo / "AGENTS.md", "real.md")
        self.assertEqual(self.run_sync(repo)[0], 0)
        self.assertTrue((repo / "AGENTS.md").is_symlink())
        self.assertIn(BLOCK, (repo / "real.md").read_bytes().decode())

    def test_a_dangling_symlink_is_refused(self):
        repo = self.repo("a")
        self.symlink(repo / "AGENTS.md", "absent.md")
        status, _, err = self.run_sync(repo)
        self.assertEqual(status, 2)
        self.assertIn("symlink to a missing file", err)
        self.assertFalse((repo / "absent.md").exists())

    @unittest.skipUnless(os.name == "posix", "POSIX file modes")
    def test_file_modes_are_kept(self):
        def mode(path):
            return stat.S_IMODE(path.stat().st_mode)

        old = self.repo("old", "# T\n")
        (old / "AGENTS.md").chmod(0o640)
        new = self.repo("new")
        plain = self.root / "plain"
        plain.write_bytes(b"")
        self.run_sync(old, new)
        self.assertEqual(mode(old / "AGENTS.md"), 0o640)
        self.assertEqual(mode(new / "AGENTS.md"), mode(plain))

    def test_a_directory_that_is_not_a_repository_root_is_refused(self):
        repo = self.repo("a")
        (repo / "sub").mkdir()
        status, _, err = self.run_sync(repo / "sub")
        self.assertEqual(status, 2)
        self.assertIn("not a repository root", err)
        self.assertFalse((repo / "sub" / "AGENTS.md").exists())

    def test_a_git_file_marks_a_repository_root(self):
        repo = self.root / "worktree"
        repo.mkdir()
        (repo / ".git").write_bytes(b"gitdir: elsewhere\n")
        self.assertEqual(self.run_sync(repo)[0], 0)

    def test_a_created_file_mentions_docs_only_when_present(self):
        with_docs = self.repo("with")
        (with_docs / "docs").mkdir()
        without = self.repo("without")
        self.run_sync(with_docs, without)
        self.assertIn("see README.md and docs/.\n", self.content(with_docs))
        self.assertIn("see README.md.\n", self.content(without))

    def test_markers_mentioned_in_prose_or_indented_are_ignored(self):
        existing = f"Between `{START}` and {END}\n\n    {START}\n"
        repo = self.repo("a", existing)
        self.assertEqual(self.run_sync(repo)[0], 0)
        self.assertEqual(self.content(repo), existing + "\n" + WRAPPED)

    def test_a_marker_inside_a_code_fence_is_refused(self):
        for name, content in [
            ("backticks", f"```md\n{START}\n{END}\n```\n"),
            ("tildes", f"~~~~\n~~~\n{START}\n~~~~\n"),
            ("info", f"```\n```sh\n{END}\n```\n"),
        ]:
            with self.subTest(name):
                repo = self.repo(name, content)
                status, _, err = self.run_sync(repo)
                self.assertEqual(status, 2)
                self.assertIn("is in a code fence", err)
                self.assertEqual(self.content(repo), content)

    def test_markers_after_a_closed_fence_count(self):
        before = f"```sh\nls\n````\n``` not a ` fence\n{START}\n"
        repo = self.repo("a", before + f"old\n{END}\n")
        self.assertEqual(self.run_sync(repo)[0], 0)
        self.assertEqual(self.content(repo), before + BLOCK + f"{END}\n")

    def test_appending_into_an_unclosed_fence_is_refused(self):
        self.assert_refused("# T\n```sh\nls\n", "ends inside a code fence")

    def test_a_fence_on_a_list_line_is_followed(self):
        for name, marker in [
            ("dash", "- "),
            ("star", "* "),
            ("plus", "+ "),
            ("dot", "1. "),
            ("paren", "10) "),
        ]:
            pad = " " * len(marker)
            fenced = f"{marker}```sh\n{pad}ls\n{pad}```\n"
            self.assert_fence_followed(name, fenced)

    def test_a_tab_indented_line_stays_in_its_list_item(self):
        self.assert_fence_followed("content", "- ```sh\n\tls\n  ```\n")
        self.assert_fence_followed("closing", "- ```sh\n  ls\n\t```\n")

    def test_a_blank_line_stays_in_a_list_item_fence(self):
        self.assert_fence_followed("blank", "- ```sh\n  ls\n\n  pwd\n  ```\n")

    def test_a_fence_in_a_nested_list_is_followed(self):
        for name, fenced in [
            ("repeated", "- - ```sh\n    ls\n    ```\n"),
            ("one-space", " - ```sh\n   ls\n   ```\n"),
            ("under-item", "- a\n  - ```sh\n    ls\n    ```\n"),
            ("later-line", "- a\n  - b\n\n    ```sh\n    ls\n    ```\n"),
        ]:
            self.assert_fence_followed(name, fenced)

    def test_an_unclosed_fence_in_a_nested_item_is_seen(self):
        self.assert_refused(
            "- a\n  - b\n\n    ```sh\n    ls\n", "ends inside a code fence"
        )

    def test_a_later_line_fence_ends_with_its_item(self):
        unclosed = "- item\n\n  ```sh\n  ls\n\n"
        repo = self.repo("after", unclosed + "after\n")
        self.assertEqual(self.run_sync(repo)[0], 0)
        self.assertIn(BLOCK, self.content(repo))
        content = f"{unclosed}```\n{START}\n{END}\n```\n"
        repo = self.repo("example", content)
        self.assertIn("is in a code fence", self.run_sync(repo)[2])
        self.assertEqual(self.content(repo), content)

    def test_a_fence_in_an_outer_item_ends_with_that_item(self):
        existing = "- a\n  - b\n\n  ```sh\n  ls\n\nafter\n"
        repo = self.repo("a", existing)
        self.assertEqual(self.run_sync(repo)[0], 0)
        self.assertEqual(self.content(repo), existing + "\n" + WRAPPED)

    def test_an_indented_fence_outside_a_list_keeps_unindented_lines(self):
        self.assert_fence_followed("top", "  ```\nls\n  ```\n")
        self.assert_fence_followed(
            "after-a-list", "- item\n\ntext\n\n  ```\nls\n  ```\n"
        )

    def test_a_fence_ends_with_its_list_item(self):
        unclosed = "- ```sh\n  ls\n\n"
        repo = self.repo("after", unclosed + "after\n")
        self.assertEqual(self.run_sync(repo)[0], 0)
        self.assertIn(BLOCK, self.content(repo))
        content = f"{unclosed}```\n{START}\n{END}\n```\n"
        repo = self.repo("example", content)
        self.assertIn("is in a code fence", self.run_sync(repo)[2])
        self.assertEqual(self.content(repo), content)

    def test_four_spaces_do_not_open_a_fence(self):
        for name, line in [("fence", "```"), ("list", "- ```")]:
            with self.subTest(name):
                existing = f"# T\n\n    {line}\n"
                repo = self.repo(name, existing)
                self.assertEqual(self.run_sync(repo)[0], 0)
                self.assertEqual(
                    self.content(repo), existing + "\n" + WRAPPED
                )

    def test_four_spaces_do_not_close_a_fence(self):
        self.assert_refused("```\n    ```\n", "ends inside a code fence")

    def test_a_file_that_is_not_utf8_is_refused(self):
        repo = self.repo("a")
        (repo / "AGENTS.md").write_bytes(b"caf\xe9\n")
        status, _, err = self.run_sync(repo)
        self.assertEqual(status, 2)
        self.assertIn("not UTF-8", err)
        self.assertEqual((repo / "AGENTS.md").read_bytes(), b"caf\xe9\n")

    def test_a_byte_order_mark_is_kept(self):
        for name, head in [("title", "# T\n"), ("marker", "")]:
            with self.subTest(name):
                before = f"\ufeff{head}{START}\n"
                repo = self.repo(name, before + f"old\n{END}\n")
                self.assertEqual(self.run_sync(repo)[0], 0)
                self.assertEqual(
                    self.content(repo), before + BLOCK + f"{END}\n"
                )

    def test_trailing_spaces_in_the_block_survive(self):
        block = "a hard break  \nnext\n"
        self.template.write_bytes(f"{START}\n{block}{END}\n".encode())
        repo = self.repo("a", "")
        self.run_sync(repo)
        self.assertEqual(self.content(repo), f"{START}\n{block}{END}\n")

    def test_the_template_agents_file_holds_one_block(self):
        block = sync.load_block(sync.TEMPLATE)
        self.assertIn("## Organisation rules", block)
        self.assertIn("### Changes", block)


if __name__ == "__main__":
    unittest.main()
