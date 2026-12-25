"""Use only synthetic inputs. Compiler tests run when the tools are on PATH."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch

CPP = '''#include "SIDEGame/CreatureObject.h"
// A commented decoy: int column = -1;
struct SharedCreatureObjectTemplate {
    enum { SP_human = 0, SP_ewok = 22, SP_sullustan = 49, GE_male = 0, GE_female = 1 };
};
struct CreatureObject {
    int species, gender;
    char const *path;
    char const *getObjectTemplateName() const { return path; }
    int METHOD() const;
};
int CreatureObject::METHOD() const {
    int column = -1;
    switch (species) {
    case SharedCreatureObjectTemplate::SP_human: column = 1; break;
    case SharedCreatureObjectTemplate::SP_sullustan: column = 19; break;
    default: column = 3;
    }
    switch (gender) {
    case SharedCreatureObjectTemplate::GE_female: column += 1; break;
    default: break;
    }
    return column;
}
int main() {
    char const *names[] = {
        "object/creature/player/PREFIXewok_male.iff",
        "object/creature/player/PREFIXewok_female.iff",
        "object/creature/player/PREFIXewok_female.iff.extra",
        "object/creature/player/OTHER_ewok_male.iff",
        "object/creature/npc/ewok_female.iff", "", nullptr
    };
    for (int s = 0; s < 256; ++s)
        for (int g = 0; g < 3; ++g)
            for (int i = 0; i < 7; ++i) {
                int base = s == 0 ? 1 : s == 49 ? 19 : 3;
                if (s == 22 && i == g && g < 2) base = 25;
                CreatureObject p = {s,g,names[i]};
                if (p.METHOD() != base + (g == 1)) return 1;
            }
}
'''

JAVA = {
    "library/skill.java": '''
    static final int NUM_STATS = 6;
    public static int getPlayerStatForLevel(obj_id actor, int rank, String label) throws InterruptedException {
        if (rank < 1 || rank > 90) return -1;
        int id = getSpecies(actor);
        if (id > 7) { if (id == 49) id = 9; else id = 0; }
        return id * NUM_STATS + Integer.parseInt(label);
    }''',
    "library/utils.java": '''
    public static String getPlayerSpeciesName(int value) throws InterruptedException {
        switch (value) { case 0: return "first"; default: return "fallback"; }
    }''',
    "player/species_innate.java": '''
    public int OnAttach(obj_id who) throws InterruptedException {
        int tag = getSpecies(who);
        switch (tag) {
            case 0: grantSkill(who, "control"); break;
            default: detachScript(who); break;
        }
        return 17;
    }''',
    "player/base/base_player.java": '''
    public int OnLogin(obj_id target) throws InterruptedException {
        return ++target.visits;
    }''',
}

MOCKS = {
    "obj_id.java": '''package script;
public class obj_id {
    int id;
    String name;
    public int visits;
    boolean detached;
    java.util.Set<String> grants = new java.util.HashSet<>();
    obj_id(int species, String value) { id = species; name = value; }
}
''',
    "base_script.java": '''package script;
public class base_script {
    public static String getTemplateName(obj_id p) { return p.name; }
    public static int getSpecies(obj_id p) { return p.id; }
    public static void detachScript(obj_id p) { p.detached = true; }
    public static boolean hasSkill(obj_id p, String key) { return p.grants.contains(key); }
    public static boolean grantSkill(obj_id p, String key) {
        if (!p.grants.add(key)) throw new AssertionError("repeated grant");
        return true;
    }
}
''',
    "Probe.java": '''package script;
import script.library.*;
import script.player.species_innate;
import script.player.base.base_player;
public class Probe {
    public static void main(String[] args) throws Exception {
        species_innate attach = new species_innate();
        base_player login = new base_player();
        for (String sex : new String[]{"male", "female"}) {
            obj_id p = new obj_id(22, "object/creature/player/ewok_" + sex + ".iff");
            assert attach.OnAttach(p) == 17 && !p.detached && p.grants.size() == 4;
            p.grants.remove("species_ewok");
            assert login.OnLogin(p) == 1 && login.OnLogin(p) == 2;
            assert p.grants.equals(java.util.Set.of("species_ewok", "social_language_basic_speak",
                "social_language_basic_comprehend", "social_language_wookiee_comprehend"));
            for (int level = 1; level <= 90; level++)
                for (int n = 1; n <= 6; n++)
                    assert skill.getPlayerStatForLevel(p,level,""+n) == 12*6+n;
            assert skill.getPlayerStatForLevel(p,91,"1") == -1;
        }
        for (obj_id p : new obj_id[] {new obj_id(22,null), new obj_id(22,"object/creature/npc/ewok_male.iff"),
            new obj_id(49,"object/creature/player/ewok_male.iff")}) {
            attach.OnAttach(p);
            login.OnLogin(p);
            assert p.grants.isEmpty() && p.detached;
            assert skill.getPlayerStatForLevel(p,1,"1") == (p.id == 49 ? 55 : 1);
        }
        assert utils.getPlayerSpeciesName(22).equals("ewok");
        assert utils.getPlayerSpeciesName(0).equals("first");
        assert utils.getPlayerSpeciesName(49).equals("fallback");
    }
}
''',
}


class TestSourceIntegration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "stage"
        self.indices = self.root / "indices.json"
        self.indices.write_text('{"male_column":25,"female_column":26,"stat_block":12}')
        self.inputs = self.root / "input"
        for name, body in JAVA.items():
            p = self.inputs / name
            p.parent.mkdir(parents=True, exist_ok=True)
            pkg = ".".join(p.relative_to(self.inputs).parent.parts)
            p.write_bytes((f"package script.{pkg};\nimport script.*;\npublic class {p.stem} extends base_script {{"
                           + body + "\n}\n").encode())
        for side, method in [("client", "isAppearanceWearable"), ("server", "isAppearanceEquippable")]:
            cpp = CPP.replace("SIDE", side).replace("METHOD", method)
            cpp = cpp.replace("PREFIX", "shared_" if side == "client" else "")
            cpp = cpp.replace("OTHER_", "" if side == "client" else "shared_")
            (self.inputs / (side + ".cpp")).write_bytes(cpp.replace("\n", "\r\n").encode())

    def stage(self):
        return patch.stage(self.inputs / "client.cpp", self.inputs / "server.cpp",
                           self.inputs, self.indices, self.out)

    def test_stage_only(self):
        before = {p: p.read_bytes() for p in self.inputs.rglob("*") if p.is_file()}
        self.assertEqual(len(self.stage()), 6)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(len(list(self.out.rglob("*.cpp"))), 2)
        self.assertEqual(len(list(self.out.rglob("*.java"))), 4)
        for p in self.out.rglob("*.cpp"):
            self.assertNotIn(b"\n", p.read_bytes().replace(b"\r\n", b""))
        with self.assertRaises(patch.Conflict):
            self.stage()

    def test_bad_indices(self):
        for mod in ({"stat_block": True}, {"female_column": 28}, {"stat_block": 1}, {"male_column": "25"}):
            values = dict(male_column=25, female_column=26, stat_block=12)
            self.indices.write_text(json.dumps({**values, **mod}))
            with self.assertRaises(patch.Conflict):
                self.stage()
            self.assertFalse(self.out.exists())

    def test_changed_source(self):
        for rel, old, new in [
            ("client.cpp", "column = 19", "column = 25"),
            ("server.cpp", "column += 1", "column += 2"),
            ("library/utils.java", "case 0", "case 22"),
            ("library/skill.java", "id = 9", "id = 12"),
            ("player/species_innate.java", "detachScript", "removed"),
            ("player/base/base_player.java", "OnLogin", "different"),
        ]:
            p = self.inputs / rel
            original = p.read_bytes()
            p.write_bytes(original.replace(old.encode(), new.encode()))
            with self.assertRaises(patch.Conflict, msg=rel):
                self.stage()
            self.assertFalse(self.out.exists())
            p.write_bytes(original)

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK unavailable")
    def test_scripts(self):
        self.stage()
        for name, code in MOCKS.items():
            (self.out / "script" / name).write_text(code)
        sources = [str(p.relative_to(self.out)) for p in self.out.rglob("*.java")]
        subprocess.run(["javac", "-proc:none", "-d", ".", *sources], cwd=self.out, check=True)
        subprocess.run(["java", "-ea", "-cp", ".", "script.Probe"], cwd=self.out, check=True)

    @unittest.skipUnless(shutil.which("c++") or shutil.which("cl"), "C++ compiler unavailable")
    def test_native(self):
        self.stage()
        for source in self.out.rglob("*.cpp"):
            for side in ("client", "server"):
                directory = source.parent / (side + "Game")
                directory.mkdir()
                (directory / "CreatureObject.h").touch()
            exe = "probe.exe" if os.name == "nt" else "probe"
            command = (["c++", "-std=c++11", source.name, "-o", exe] if shutil.which("c++")
                       else ["cl", "/nologo", "/EHsc", source.name, "/Fe:" + exe])
            subprocess.run(command, cwd=source.parent, check=True)
            subprocess.run([source.parent / exe], cwd=source.parent, check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
