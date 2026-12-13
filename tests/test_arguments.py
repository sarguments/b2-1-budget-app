"""실제 저장소를 만들지 않고 가계부 명령의 인자를 검사한다."""

import unittest
from pathlib import Path

from budget_app.arguments import build_parser


class ArgumentTests(unittest.TestCase):
    def test_data_dir_before_or_after_category_action(self):
        commands = (
            ["--data-dir", "example", "category", "list"],
            ["category", "list", "--data-dir", "example"],
        )
        for command in commands:
            with self.subTest(command=command):
                args = build_parser().parse_args(command)
                self.assertEqual((args.command, args.action), ("category", "list"))
                self.assertEqual(args.data_dir, Path("example"))

    def test_option_abbreviation_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "명령 인자를 확인하세요"):
            build_parser().parse_args(["list", "--lim", "5"])
