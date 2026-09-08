#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import unittest

from dryer_calculator import (
    DryerInput,
    calculate,
    humidity_ratio_from_rh,
    removed_moisture_rate_formula,
)


class TestDryerCalculator(unittest.TestCase):
    def test_published_article_results(self):
        """Режим article должен воспроизводить контрольные числа публикации."""
        r = calculate(DryerInput(), mode="article")

        expected = {
            "W": 0.109,
            "x0": 0.012,
            "I0": 52.0,
            "I1": 189.0,
            "x2": 0.054,
            "L": 2.07,
            "V": 2.36,
            "rho_da": 0.922,
            "rho_v": 0.572,
            "Ar": 46309.48,
            "Re_mf": 18.35,
            "w_mf": 0.365,
            "w_carry": 6.497,
            "w": 0.84,
            "D_selected": 2.0,
            "Re_work": 41.31,
            "epsilon": 0.422,
            "beta": 0.194,
            "H": 0.16,
            "H_sep": 0.8,
            "H_total": 0.96,
            "n_holes": 30000.0,
            "dP_total": 1993.292,
        }

        for key, value in expected.items():
            self.assertAlmostEqual(r[key], value, places=6, msg=key)

    def test_standard_psychrometric_x0(self):
        """Проверяем, что психрометрия реально считается формулой, а не подставляется."""
        x = humidity_ratio_from_rh(20.0, 72.0, 101.325)
        self.assertTrue(0.010 < x < 0.011)

    def test_article_contains_W_arithmetic_mismatch(self):
        """
        Напечатанная в статье формула W с исходными данными дает ~0.12917,
        а опубликованный результат равен 0.109.
        """
        W = removed_moisture_rate_formula(DryerInput())
        self.assertAlmostEqual(W, 0.1291666666667, places=10)
        self.assertNotAlmostEqual(W, 0.109, places=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
