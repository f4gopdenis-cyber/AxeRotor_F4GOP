"""Photo satellite : chaque endroit de la photo tombe a sa place sur la carte."""
import math
import os
import sys
import unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, SRC)
import AxeRotor_F4GOP as axe  # noqa: E402


class Photo(unittest.TestCase):
    N, LARGE, HAUT = 600, 2048, 1024

    def test_place_des_villes(self):
        """Le carreau ou tombe une ville, d'apres cap_distance, contient ses longitude et latitude."""
        for lat0, lon0 in ((48.7, -0.6), (-33.8, 151.0), (64.0, -179.0)):
            mailles = axe.maillage(self.N, lat0, lon0, self.LARGE, self.HAUT)
            for lat, lon in ((40.7, -74), (35.7, 139.7), (-23.5, -46.6), (-17.8, 178), (71, 25), (-34, 18.4)):
                cap, km = axe.cap_distance(lat0, lon0, lat, lon)
                q, a = self.N / 2 * km / (6371 * math.pi), math.radians(cap)
                x, y = self.N / 2 + q * math.sin(a), self.N / 2 - q * math.cos(a)
                (x0, y0, x1, y1), s = next(m for m in mailles if m[0][0] <= x < m[0][2] and m[0][1] <= y < m[0][3])
                u, v = (x - x0) / (x1 - x0), (y - y0) / (y1 - y0)
                px, py = ((s[i] * (1 - v) + s[i + 2] * v) * (1 - u) + (s[i + 6] * (1 - v) + s[i + 4] * v) * u
                          for i in (0, 1))
                ecart = ((px / self.LARGE - 1) * 360 - lon + 180) % 360 - 180
                self.assertLess(abs(ecart), 1.0, (lat0, lon0, lat, lon))
                self.assertLess(abs((0.5 - py / self.HAUT) * 180 - lat), 1.0, (lat0, lon0, lat, lon))

    def test_images(self):
        photos = axe.projeter_photo(201, 48.7, -0.6)
        self.assertEqual([im.size for im in photos], [(201, 201)] * 2)


if __name__ == "__main__":
    unittest.main()
