"""Tests for local skill discovery and explicit activation."""
import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from app.database import initialize_database
from app.skills import manager
class SkillManagerTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)/"skills"; self.root.mkdir(); self.database=Path(self.temp.name)/"aeris.sqlite3"; initialize_database(self.database)
  self.skill=self.root/"sample-skill"; self.skill.mkdir()
  (self.skill/"skill.json").write_text(json.dumps({"id":"sample-skill","name":"Sample Skill","version":"1.0.0","description":"A test skill","tags":["test"]}),encoding="utf-8")
  (self.skill/"SKILL.md").write_text("# Instructions\nDo useful work.",encoding="utf-8")
 def tearDown(self): self.temp.cleanup()
 def test_new_skills_are_discovered_disabled_by_default(self):
  with patch.object(manager,"skills_root",return_value=self.root): skills=manager.discover_skills(path=self.database)
  self.assertEqual(len(skills),1); self.assertFalse(skills[0]["enabled"]); self.assertIsNone(skills[0]["instructions"])
 def test_activation_is_persisted_and_instructions_load_only_when_enabled(self):
  with patch.object(manager,"skills_root",return_value=self.root):
   updated=manager.set_skill_enabled("sample-skill",True,path=self.database); loaded=manager.load_enabled_instructions(path=self.database)
  self.assertTrue(updated["enabled"]); self.assertEqual(loaded[0]["id"],"sample-skill"); self.assertIn("Do useful work",loaded[0]["instructions"])
 def test_unknown_skill_cannot_be_enabled(self):
  with patch.object(manager,"skills_root",return_value=self.root): self.assertIsNone(manager.set_skill_enabled("not-installed",True,path=self.database))
 def test_manifest_directory_symlink_cannot_escape_skills_root(self):
  outside=Path(self.temp.name)/"outside"; outside.mkdir(); (outside/"skill.json").write_text(json.dumps({"id":"outside-skill","name":"Outside"}),encoding="utf-8"); (outside/"SKILL.md").write_text("Nope",encoding="utf-8")
  try: (self.root/"escaped").symlink_to(outside,target_is_directory=True)
  except (OSError,NotImplementedError): self.skipTest("Directory symlinks are unavailable on this platform")
  with patch.object(manager,"skills_root",return_value=self.root): skills=manager.discover_skills(path=self.database)
  self.assertEqual([item["id"] for item in skills],["sample-skill"])
if __name__=="__main__": unittest.main()
