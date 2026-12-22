import unittest
from unittest.mock import call, patch

import news_sender


class EntameclipImageVariantTests(unittest.TestCase):
    def test_tries_png_before_jpg(self):
        source = (
            "https://cdn.entameclip.com/2026/12/"
            "pic20261219nogizaka46daikanshasai10-1200x800.webp"
        )
        expected_png = (
            "https://cdn.entameclip.com/2026/12/"
            "pic20261219nogizaka46daikanshasai10.png"
        )

        with patch.object(
            news_sender,
            "is_entameclip_image_available",
            side_effect=(False, True),
        ) as is_available:
            result = news_sender.resolve_entameclip_image_url(source)

        expected_jpg = expected_png.replace(".png", ".jpg")
        self.assertEqual(result, expected_jpg)
        self.assertEqual(
            is_available.call_args_list,
            [
                call(expected_png),
                call(expected_jpg),
            ],
        )

    def test_uses_png_without_trying_jpg_when_available(self):
        source = (
            "https://cdn.entameclip.com/2026/12/"
            "pic20261208nogizaka46rakutenmusic1.webp"
        )
        expected_png = source.removesuffix(".webp") + ".png"

        with patch.object(
            news_sender,
            "is_entameclip_image_available",
            return_value=True,
        ) as is_available:
            result = news_sender.resolve_entameclip_image_url(source)

        self.assertEqual(result, expected_png)
        is_available.assert_called_once_with(expected_png)

    def test_uses_webp_when_png_and_jpg_are_unavailable(self):
        source = (
            "https://cdn.entameclip.com/2026/12/"
            "pic20261208nogizaka46rakutenmusic1.webp"
        )

        with patch.object(
            news_sender,
            "is_entameclip_image_available",
            return_value=False,
        ) as is_available:
            result = news_sender.resolve_entameclip_image_url(source)

        self.assertEqual(result, source)
        self.assertEqual(is_available.call_count, 2)


if __name__ == "__main__":
    unittest.main()
