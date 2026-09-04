import unittest

from alpha_research.formula import Formula, FormulaError


class FormulaTests(unittest.TestCase):
    def test_commutative_formula_has_one_canonical_hash(self) -> None:
        a, b = Formula.feature("price.close"), Formula.feature("volume.relative")
        left = Formula("add", (a, b), {}).canonical()
        right = Formula("add", (b, a), {}).canonical()
        left.validate()
        self.assertEqual(left.formula_hash, right.formula_hash)

    def test_rejects_unbounded_feature_namespace(self) -> None:
        with self.assertRaises(FormulaError):
            Formula.feature("future.return").validate()

    def test_formula_parameters_are_immutable(self) -> None:
        formula = Formula.feature("price.close")
        with self.assertRaises(TypeError):
            formula.params["name"] = "price.open"  # type: ignore[index]
