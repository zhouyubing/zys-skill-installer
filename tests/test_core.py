#!/usr/bin/env python3
"""最小回归集（零第三方依赖）。

覆盖四类最容易回归的判定：
  1. resolve 六档落位（档 1 / 3 / 6，含只读目录排除）
  2. update 的三分类差异比对
  3. 覆盖阶段的本地状态保全白名单
  4. 安全护栏：仓库地址白名单、zip-slip 防护

跑法：
  python -m unittest discover -s tests -v
  python tests/test_core.py
"""
import importlib.util
import os
import shutil
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load(filename):
    """脚本名带连字符，不能直接 import，按路径加载。"""
    path = os.path.join(SCRIPTS, filename)
    name = filename.replace("-", "_").replace(".py", "")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


resolve_mod = load("resolve-artifact-dir.py")
update_mod = load("update-skill.py")


class TestResolveTiers(unittest.TestCase):
    """六档判定：只测最易被改坏的 1 / 3 / 6 档。"""

    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="si-resolve-")
        # 本组只验证「档位解析」，不验证 ad-hoc 判定：
        # 临时目录会被 is_ad_hoc 判为 %TEMP% 空间而强制回落档 6，故此处绕开。
        self._orig_ad_hoc = resolve_mod.is_ad_hoc
        resolve_mod.is_ad_hoc = lambda cwd: None

    def tearDown(self):
        resolve_mod.is_ad_hoc = self._orig_ad_hoc
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_tier1_explicit_dir_wins(self):
        r = resolve_mod.resolve(self.ws, override=os.path.join(self.ws, "forced"))
        self.assertEqual(r["tier"], 1)

    def test_tier6_default_without_guidance(self):
        r = resolve_mod.resolve(self.ws)
        self.assertEqual(r["tier"], 6)

    def test_tier3_prefers_report_dir_over_readonly_case(self):
        """回归 v1.8.1：只读的源材料库不得被当成报告落位。"""
        os.makedirs(os.path.join(self.ws, "Case"))
        os.makedirs(os.path.join(self.ws, "03-想法与记录"))
        with open(os.path.join(self.ws, "AGENTS.md"), "w", encoding="utf-8") as f:
            f.write("**落盘规则**：案例源文件 → `Case`；过程记录 / 报告 → `03-想法与记录`。\n")
        r = resolve_mod.resolve(self.ws)
        self.assertEqual(r["tier"], 3)
        self.assertTrue(r["dir"].rstrip("\\/").endswith("03-想法与记录"), r["dir"])


class TestDiffClassification(unittest.TestCase):
    """更新时的三分类：改 / 新增 / 本地独有。"""

    def setUp(self):
        base = tempfile.mkdtemp(prefix="si-diff-")
        self.local = os.path.join(base, "local")
        self.repo = os.path.join(base, "repo")
        os.makedirs(self.local)
        os.makedirs(self.repo)
        self._w(self.local, "same.md", "same")
        self._w(self.repo, "same.md", "same")
        self._w(self.local, "changed.md", "old")
        self._w(self.repo, "changed.md", "new")
        self._w(self.local, "local_only.md", "x")
        self._w(self.repo, "repo_only.md", "y")

    def _w(self, root, name, text):
        with open(os.path.join(root, name), "w", encoding="utf-8") as f:
            f.write(text)

    def test_three_way_classification(self):
        d = update_mod.diff_tree(self.local, self.repo)
        self.assertEqual(d["changed"], ["changed.md"])
        self.assertEqual(d["repo_added"], ["repo_only.md"])
        self.assertEqual(d["local_only"], ["local_only.md"])


class TestPreservedState(unittest.TestCase):
    """覆盖阶段永不触碰的本地状态。"""

    def test_preserved_paths(self):
        for rel in ("config.json", "_audits/x-安全审计报告-20261212.md",
                    "_skillhub_meta.json", "_knot_meta.json"):
            self.assertTrue(update_mod.is_preserved(rel), rel)

    def test_normal_paths_not_preserved(self):
        for rel in ("SKILL.md", "scripts/update-skill.py", "references/pitfalls.md"):
            self.assertFalse(update_mod.is_preserved(rel), rel)


class TestSecurityGuards(unittest.TestCase):
    """地址白名单与 zip-slip 防护。"""

    def test_repo_path_accepts_valid(self):
        for raw in ("https://github.com/owner/repo", "owner/repo", "owner/repo.git",
                    "https://github.com/owner/repo/"):
            self.assertEqual(update_mod.repo_path(raw), "owner/repo", raw)

    def test_repo_path_rejects_invalid(self):
        for raw in ("https://gitlab.com/owner/repo", "owner", "owner/repo/extra",
                    "owner repo", "", None):
            self.assertEqual(update_mod.repo_path(raw), "", repr(raw))

    def test_safe_extract_blocks_zip_slip(self):
        tmp = tempfile.mkdtemp(prefix="si-zip-")
        try:
            z = os.path.join(tmp, "evil.zip")
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("SKILL.md", "ok")
                zf.writestr("../../escaped.txt", "pwned")
                zf.writestr("/abs/evil.txt", "pwned")
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            with zipfile.ZipFile(z) as zf:
                bad = update_mod.safe_extract(zf, out)
            self.assertEqual(len(bad), 2, bad)
            self.assertTrue(os.path.isfile(os.path.join(out, "SKILL.md")))
            self.assertFalse(os.path.exists(os.path.join(os.path.dirname(tmp), "escaped.txt")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestSelfLocating(unittest.TestCase):
    """任意客户端布局下，技能根都应由「本技能所在位置」反推，而非写死某个客户端目录。"""

    def _locate(self, *layout):
        tmp = tempfile.mkdtemp(prefix="si-loc-")
        try:
            scripts = os.path.join(tmp, *layout, "scripts")
            os.makedirs(scripts)
            shutil.copy(os.path.join(SCRIPTS, "_paths.py"), os.path.join(scripts, "_paths.py"))
            import subprocess
            import sys
            env = {k: v for k, v in os.environ.items()
                   if k not in ("SKILLS_ROOT", "SKILL_HOME", "WORKBUDDY_HOME")}
            r = subprocess.run([sys.executable, os.path.join(scripts, "_paths.py")],
                               capture_output=True, text=True, env=env)
            got = {}
            for line in r.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    got[k.strip().split()[0]] = v.strip()
            return os.path.realpath(tmp), got
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_workbuddy_layout(self):
        tmp, got = self._locate(".workbuddy", "skills", "zys-skill-installer")
        self.assertEqual(os.path.realpath(got["SKILLS_ROOT"]), os.path.realpath(os.path.join(tmp, ".workbuddy", "skills")))

    def test_other_client_layout(self):
        """豆包工作等客户端：.agents/skills。"""
        tmp, got = self._locate(".agents", "skills", "zys-skill-installer")
        self.assertEqual(os.path.realpath(got["SKILLS_ROOT"]), os.path.realpath(os.path.join(tmp, ".agents", "skills")))
        self.assertEqual(os.path.realpath(got["DATA_HOME"]), os.path.realpath(os.path.join(tmp, ".agents")))

    def test_grouped_layout(self):
        """归集型：skills/<group>/<name> 应上溯到 skills。"""
        tmp, got = self._locate(".agents2", "skills", "grp", "zys-skill-installer")
        self.assertEqual(os.path.realpath(got["SKILLS_ROOT"]), os.path.realpath(os.path.join(tmp, ".agents2", "skills")))


class TestPrecheckContract(unittest.TestCase):
    """卸载前体检是只读能力，至少要保证"不存在即报错、不误删"。"""

    def test_missing_skill_returns_2(self):
        import subprocess
        import sys
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "precheck-uninstall.py"),
                            "--skill", "definitely-not-installed-xyz"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("未找到技能目录", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
