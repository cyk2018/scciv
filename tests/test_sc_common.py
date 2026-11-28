import unittest

from pipeline.build.sc_common import norm_name


class NormNameTests(unittest.TestCase):
    def test_autonomous_prefectures_keep_their_state_suffix(self):
        self.assertEqual(norm_name("阿坝藏族羌族自治州"), "阿坝州")
        self.assertEqual(norm_name("甘孜藏族自治州"), "甘孜州")
        self.assertEqual(norm_name("凉山彝族自治州"), "凉山州")


if __name__ == "__main__":
    unittest.main()
