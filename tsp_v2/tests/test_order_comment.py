from __future__ import annotations

import unittest

from tsp_v2.order_comment import (
    MAX_ORDER_COMMENT_LENGTH,
    decode_order_comment,
    encode_order_comment,
    token_matches,
)


class OrderCommentTests(unittest.TestCase):
    def test_encode_produces_compact_ascii_comment(self) -> None:
        comment = encode_order_comment("a9f4807d-3315-4e0d-a616-1234567890ab")

        self.assertEqual(comment, "TSP2|a9f4807d33154e0d")
        self.assertLessEqual(len(comment), MAX_ORDER_COMMENT_LENGTH)
        self.assertTrue(comment.isascii())

    def test_decode_and_match_use_the_submission_uuid_token(self) -> None:
        submission_uuid = "a9f4807d-3315-4e0d-a616-1234567890ab"
        token = decode_order_comment(encode_order_comment(submission_uuid))

        self.assertTrue(token_matches(token, submission_uuid))
        self.assertFalse(token_matches(token, "b9f4807d-3315-4e0d-a616-1234567890ab"))

    def test_invalid_comments_and_submission_ids_fail_closed(self) -> None:
        self.assertIsNone(decode_order_comment("TSP2|not-a-hex-token"))
        self.assertFalse(token_matches("a9f4807d33154e0d", "not-a-submission-id"))
        with self.assertRaises(ValueError):
            encode_order_comment("too-short")


if __name__ == "__main__":
    unittest.main()
