import unittest
from dataclasses import replace
from math import nan, pi
from dryer_research import ResearchInput, calculate, diffusion, humidity, enthalpy


class ResearchChecks(unittest.TestCase):
    def test_conservation_across_scenarios(self):
        base = ResearchInput()
        for g in (.1,.7,2):
            for d in (.1,.4,1.2):
                for pressure in (85,101.325,120):
                    p=replace(base,product_kg_s=g,particle_mm=d,pressure_kPa=pressure)
                    r=calculate(p)
                    self.assertLess(abs(r['material_mass_residual']),1e-12)
                    self.assertLess(abs(r['moisture_residual']),1e-12)
                    self.assertLess(abs(r['energy_residual_kW']),1e-9)
                    self.assertLess(abs(r['saturation_line_residual']),1e-9)
                    # Independent wet-feed and final-product water inventory.
                    self.assertAlmostEqual(r['feed_kg_s']*.16-g*.005,r['W'])

    def test_scale_invariance(self):
        a=calculate(); b=calculate(replace(ResearchInput(),product_kg_s=1.4))
        self.assertAlmostEqual(b['L']/a['L'],2)
        self.assertAlmostEqual((b['Dc']/a['Dc'])**2,2)
        self.assertAlmostEqual(a['x2'],b['x2'])
        self.assertAlmostEqual(a['h_ideal'],b['h_ideal'])

    def test_reference_properties(self):
        self.assertAlmostEqual(diffusion(20,101.325,ResearchInput()),21.9e-6)
        self.assertAlmostEqual(humidity(20,.72,101.325),.01051,delta=1e-5)
        self.assertEqual(enthalpy(0,0),0)

    def test_geometric_identity_and_transfer_scaling(self):
        r=calculate(); p=ResearchInput()
        self.assertAlmostEqual(r['n']*pi*p.hole_m**2/4/(pi*r['Dc']**2/4),p.open_fraction)
        slow=calculate(replace(p,transfer_efficiency=.5))
        self.assertAlmostEqual(slow['h_ideal'],2*r['h_ideal'])
        self.assertAlmostEqual(calculate(replace(p,hole_m=.004))['H_sep'],2*r['H_sep'])

    def test_physical_trends(self):
        p=ResearchInput(); r=calculate(p)
        self.assertGreater(calculate(replace(p,heat_loss_fraction=.2))['L'],r['L'])
        self.assertGreater(calculate(replace(p,pressure_kPa=120))['rho_g'],r['rho_g'])
        self.assertLess(calculate(replace(p,open_fraction=.04))['dP_grid'],r['dP_grid'])

    def test_invalid_inputs(self):
        for changes in ({'product_kg_s':0},{'moisture_in':.005},{'particle_mm':-1},
                        {'fluidization_number':1},{'open_fraction':0},{'rh_in':2},
                        {'product_kg_s':nan},{'hot_air_C':60},{'pressure_kPa':0},
                        {'transfer_efficiency':0},{'particle_density':.1}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                calculate(replace(ResearchInput(),**changes))


if __name__=='__main__':
    unittest.main()
