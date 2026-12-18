"""Exercise only the evaluated Bevel comparison. No Blender or third party modules."""
from array import array
import importlib.util
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from surface_workflow.jobs import Failure

# Import the real module in isolation. studio.__init__ is Blender-only.
spec = importlib.util.spec_from_file_location(
    "surface_workflow.studio.evaluated",
    Path(__file__).resolve().parents[1] / "studio/evaluated.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
LIMIT, reference = module.LIMIT, module.reference


class EvaluatedBevelTests(unittest.TestCase):
    def setUp(self):
        self.start = array("f", [0.125, 0.5])
        self.raw, self.frozen = reference(self.start, True)

    def test_compare_to_initial_not_last(self):
        step = 2**-26
        other = array("f", [0.125 + step, 0.5 - 2**-25])
        before = other.tobytes()
        anchor, frozen = reference(other, True, self.frozen)
        self.assertEqual((anchor, frozen), (self.raw, self.frozen))
        self.assertEqual(other.tobytes(), before)
        with self.assertRaises(Failure):
            reference(array("f", [0.125 + 2 * step, 0.5]), True, frozen)

    def test_domain_and_nonfinite(self):
        for value in (float("nan"), float("inf"), -0.1, 1.1):
            with self.subTest(value=value), self.assertRaises(Failure):
                reference(array("f", [value, 0.5]), True, self.frozen)
        for value in (float("nan"), float("inf")):
            with self.assertRaises(Failure):
                reference(array("f", [value]), True)
        for value in (-0.125, 1.5):
            data = array("f", [value])
            self.assertEqual(reference(data, True), (data.tobytes(), None))

    def test_exact_when_not_eligible_or_too_large(self):
        self.assertEqual(reference(self.start, False), (self.raw, None))
        with self.assertRaises(Failure):
            reference(self.start, False, self.frozen)
        data = array("f", [1.0]) * (LIMIT // 4)
        raw, pieces = reference(data, True)
        self.assertTrue(all(len(piece) <= 512 for piece in pieces))
        self.assertEqual(reference(data, True, pieces)[0], raw)
        data.append(1.0)
        self.assertEqual(reference(data, True), (data.tobytes(), None))
        with self.assertRaises(Failure):
            reference(data, True, pieces)

    def test_invalid_length(self):
        with self.assertRaises(Failure):
            reference(self.start[:1], True, self.frozen)
        for pieces in ([], [""], ["A" * 513], [0], "AAAA"):
            with self.subTest(pieces=pieces), self.assertRaises(Failure):
                reference(self.start, True, pieces)


if __name__ == "__main__":
    unittest.main()
