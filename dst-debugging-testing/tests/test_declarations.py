"""Synthetic declaration/CLI regressions; no game files or Lua execution."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import dst_lua_check as lc


class DeclarationFactsTests(unittest.TestCase):
    def methods(self, body, prefix="local C = Class(function(self) end)\n"):
        return lc.declared_methods(prefix + body + "\nreturn C")[0]

    def test_non_callable_assignments_and_dynamic_rhs(self):
        for expression in ("1", "false", "true", "nil", "'text'", "{}", "unknown", "C.Missing",
                           "factory()", "known()", "known or fallback", "known .. suffix"):
            with self.subTest(expression=expression):
                self.assertNotIn("Run", self.methods("local function known() end\nC.Run = " + expression))

    def test_function_forms_and_aliases(self):
        source = """
            local function helper(self) end
            function C:Colon() end
            function C.Dot(self) end
            C.Assigned = function(self) end
            C.Helper = helper
            C.Alias = C.Colon
            C['Indexed'] = (helper)
            local alias = C.Dot
            C.Captured = alias
        """
        self.assertEqual(self.methods(source), {"Colon", "Dot", "Assigned", "Helper", "Alias", "Indexed", "Captured"})

    def test_later_overrides_and_snapshot_alias(self):
        for value in ("0", "false", "nil", "unknown", "factory()"):
            with self.subTest(value=value):
                self.assertNotIn("Run", self.methods("function C:Run() end\nC.Run=" + value))
        self.assertEqual(self.methods("function C:Run() end\nC.Saved=C.Run\nC.Run=false"), {"Saved"})
        self.assertEqual(self.methods("C.Run=false\nfunction C:Run() end"), {"Run"})

    def test_local_shadow_does_not_modify_exported_receiver(self):
        self.assertEqual(self.methods("""
            function C:Run() end
            do local C = {}; C.Run = false; function C:Other() end end
            local function unused(C) C.Run=false; function C:Leak() end end
        """), {"Run"})
        self.assertEqual(self.methods("do local C = {}; function C:Fake() end end"), set())

    def test_local_function_shadow_is_not_an_alias(self):
        self.assertEqual(self.methods("""
            local function helper() end
            do local helper=false; C.Bad=helper end
            C.Good=helper
            helper=false
            C.Later=helper
        """), {"Good"})

    def test_unrelated_receivers_and_returned_table_identity(self):
        self.assertEqual(self.methods("local Other={}\nfunction Other:Fake() end"), set())
        self.assertEqual(self.methods("function C:Old() end\nC={}\nC.New=function()end"), {"New"})
        self.assertEqual(lc.declared_methods("local Other={} function Other:Fake()end return {} ")[0], set())
        self.assertEqual(lc.declared_methods("local C={} function C:Run()end local alias=C return alias")[0], {"Run"})

    def test_conditional_writes_and_loop_shadowing(self):
        for control in ("if flag then C.Run=0 end", "while flag do C.Run=false end",
                        "for i=1,2 do C.Run=nil end", "repeat C.Run=false until flag"):
            with self.subTest(control=control):
                self.assertNotIn("Run", self.methods("function C:Run() end\n" + control))
        self.assertEqual(self.methods("if flag then C.Run=function()end else C.Run=function()end end"), {"Run"})
        self.assertEqual(self.methods("if flag then function C:Maybe()end end"), set())
        self.assertEqual(self.methods("function C:Run()end\nfor C in pairs(items) do C.Run=false end"), set())
        # The generic iterator call is unknown; a simple numeric loop only shadows its loop local.
        self.assertEqual(self.methods("function C:Run()end\nfor C=1,2 do C.Run=false end"), {"Run"})

    def test_calls_cannot_leave_stale_known_declarations(self):
        for call in ("rewrite()", "helper()", "obj:rewrite()", "obj['rewrite']()", "(function() C.Run=0 end)()"):
            with self.subTest(call=call):
                self.assertNotIn("Run", self.methods("local function helper() C.Run=0 end\nfunction C:Run()end\n" + call))
        self.assertEqual(self.methods("rewrite()\nC={}\nfunction C:Run()end"), {"Run"})

    def test_unknown_call_can_rebind_receiver_not_only_its_fields(self):
        self.assertEqual(lc.declared_methods("""
            local C={} local Saved=C
            local function change() C={} end
            change()
            function C:Run()end
            return Saved
        """)[0], set())

    def test_environment_aliases_cannot_bypass_global_binding_updates(self):
        for prefix in ("_G", "env"):
            with self.subTest(prefix=prefix):
                self.assertEqual(lc.declared_methods("local env=_G C={} function C:Run()end " + prefix + ".C={} return C")[0], set())
        self.assertEqual(lc.declared_methods("""
            _G.Class=function()return {}end
            local C=Class(function(self) self.Run=function()end end)
            return C
        """)[0], set())

    def test_comment_string_and_long_bracket_content_never_declares(self):
        self.assertEqual(self.methods("""
            -- function C:Comment() end
            --[==[ C.LongComment=function()end ]==]
            local text=[=[ function C:LongString() end ]=]
            local other="C.Quoted=function()end"
            function C:Real() end
        """), {"Real"})

    def test_constructor_self_fields_and_local_helpers(self):
        self.assertEqual(lc.declared_methods("""
            local function helper() end
            local C=Class(function(self, inst)
                self.Direct=function()end
                self.Alias=helper
                self.Scalar=5
                self.Nil=nil
                self.Dynamic=factory()
                do local self={}; function self:Hidden()end end
            end)
            function C:Scalar()end
            function C:Regular()end
            return C
        """)[0], {"Direct", "Alias", "Regular"})

    def test_constructor_conditions_do_not_become_definite_methods(self):
        self.assertEqual(lc.declared_methods("""
            local C=Class(function(self)
                if flag then self.Maybe=function()end end
                if flag then self.Both=function()end else self.Both=function()end end
            end)
            return C
        """)[0], {"Both"})

    def test_constructor_captures_respect_later_binding_or_table_writes(self):
        for source in (
            "local f=function()end local C=Class(function(self)self.Foo=f end) f=7 return C",
            "local f=function()end local C=Class(function(self)if x then self.Foo=f else self.Foo=f end end) f=7 return C",
            "local h={f=function()end} local C=Class(function(self)self.Foo=h.f end) h.f=7 return C",
        ):
            with self.subTest(source=source):
                self.assertNotIn('Foo', lc.declared_methods(source)[0])
        self.assertEqual(lc.declared_methods("""
            local f=function()end local C=Class(function(self)self.Foo=f end)
            local f=7 f=8 return C
        """)[0], {'Foo'})

    def test_constructor_unknown_self_writes_block_prototype_and_prior_fields(self):
        for statement in ("self[key]=7", "rawset(self,'Foo',7)", "mutator(self)"):
            with self.subTest(statement=statement):
                source = "local C=Class(function(self)self.Foo=function()end " + statement + " end) function C:Foo()end return C"
                self.assertNotIn('Foo', lc.declared_methods(source)[0])
        self.assertEqual(lc.declared_methods("""
            local C=Class(function(self)mutator(self) self.Foo=function()end end)
            function C:Other()end return C
        """)[0], {'Foo'})

    def test_table_literal_and_computed_keys(self):
        self.assertEqual(lc.declared_methods("return {Run=function()end, Value=1}")[0], {"Run"})
        self.assertEqual(lc.declared_methods("return {Run=function()end, [unknown]=false}")[0], set())
        self.assertEqual(lc.declared_methods("return {Run=function()end, false}")[0], {"Run"})
        self.assertEqual(self.methods("function C:Run()end\nC[key]=false"), set())

    def test_parallel_assignment_uses_original_targets_and_rhs(self):
        self.assertEqual(self.methods("function C:Run()end\nC, C.Fake = {}, C.Run"), set())
        self.assertEqual(self.methods("function C:Run()end\nC.Run,C.Copy=false,C.Run"), {"Copy"})

    def test_declaration_only_legacy_snippets(self):
        self.assertEqual(lc.declared_methods("function C:Run()end")[0], {"Run"})
        self.assertEqual(lc.declared_methods("local C=Class(function()end) function C:Run()end")[0], {"Run"})
        self.assertEqual(lc.declared_methods("function A:Run()end function B:Other()end")[0], set())

    def test_class_and_require_shadowing_and_fake_imports(self):
        self.assertEqual(self.methods("", "local Class=factory\nlocal C=Class(function(self) self.Fake=function()end end)\n"), set())
        methods, base, module = lc.declared_methods("""
            -- local Base=require('components/base')
            local text="local Base=require('components/base')"
            local C=Class(Base,function()end)
            return C
        """)
        self.assertEqual((methods, base, module), (set(), "Base", None))

    def test_unsupported_or_malformed_source_is_not_prefix_scanned(self):
        for tail in ("goto label", "C.Run=function(", "--[=[unfinished", "local x = `unsupported`"):
            with self.subTest(tail=tail):
                self.assertEqual(lc.declared_methods("function C:Run()end\n" + tail)[0], set())


class ModuleAndCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.mod = self.root / "mod"
        self.components = self.mod / "scripts" / "components"
        self.components.mkdir(parents=True)
        (self.mod / "modinfo.lua").write_text('name="synthetic"', encoding="utf-8")
        self.vanilla = self.root / "vanilla"
        (self.vanilla / "components").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, component, source):
        (self.components / (component + ".lua")).write_text(source, encoding="utf-8")

    def report(self, calls):
        (self.mod / "modmain.lua").write_text(calls, encoding="utf-8")
        return lc.run_check([self.mod], lc.VanillaSource(source_dir=self.vanilla))

    def test_inheritance_alias_and_child_overrides(self):
        self.write("base", "local B=Class(function()end) function B:Keep()end function B:Blocked()end return B")
        self.write("child", """
            local Base=require('components/base')
            local C=Class(Base,function()end)
            C.Blocked=5
            C.Alias=Base.Keep
            return C
        """)
        calls = self.report("inst.components.child:Keep()\ninst.components.child:Blocked()\ninst.components.child:Alias()")['calls']
        self.assertEqual([call['status'] for call in calls], ['DECLARED', 'NEEDS_REVIEW', 'DECLARED'])

    def test_inheritance_respects_shadow_and_constructor_override(self):
        self.write("base", "local B=Class(function()end) function B:Run()end return B")
        self.write("child", "local Base=require('components/base') local C=Class(Base,function(self) self.Run=false end) return C")
        self.assertEqual(self.report("inst.components.child:Run()")['calls'][0]['status'], 'NEEDS_REVIEW')
        self.write("child", "local Base=require('components/base') do local Base={} local C=Class(Base,function()end) return C end")
        self.assertEqual(self.report("inst.components.child:Run()")['calls'][0]['status'], 'NEEDS_REVIEW')

    def test_cyclic_inheritance_terminates(self):
        self.write("a", "local B=require('components/b') local A=Class(B,function()end) function A:Own()end return A")
        self.write("b", "local A=require('components/a') local B=Class(A,function()end) return B")
        report = self.report("inst.components.a:Own()\ninst.components.a:Missing()")
        self.assertEqual([call['status'] for call in report['calls']], ['DECLARED', 'NEEDS_REVIEW'])

    def test_repeated_require_reuses_current_module_facts(self):
        self.write('base', 'local B={} function B:Run()end return B')
        self.write('child', "local C=require('components/base') local D=require('components/base') C.Run=1 return D")
        self.assertEqual(self.report('inst.components.child:Run()')['calls'][0]['status'], 'NEEDS_REVIEW')
        self.write('child', "local C=require('components/base') C.Run=1 local D=require('components/base') return D")
        self.assertEqual(self.report('inst.components.child:Run()')['calls'][0]['status'], 'NEEDS_REVIEW')

    def test_json_cli_and_strict_exit_without_game_environment(self):
        self.write("example", "local C=Class(function()end) C.Value=1 C.Run=function()end return C")
        self.report("inst.components.example:Value()\ninst.components.example:Run()")
        env = dict(os.environ)
        env.pop("DST_GAME_HOME", None)
        env.pop("DST_DATA_DIR", None)
        command = [sys.executable, '-B', str(Path(lc.__file__)), str(self.mod), '--source-dir', str(self.vanilla), '--json']
        ordinary = subprocess.run(command, env=env, capture_output=True, text=True, encoding='utf-8')
        strict = subprocess.run(command + ['--strict'], env=env, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(ordinary.returncode, 0, ordinary.stderr)
        self.assertEqual(strict.returncode, 1, strict.stderr)
        result = json.loads(strict.stdout)
        self.assertEqual(result['summary']['declared'], 1)
        self.assertEqual(result['summary']['needs_review'], 1)
        self.assertEqual(result['syntax_errors'], [])


if __name__ == '__main__':
    unittest.main()
