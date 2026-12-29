"""Red->green test for audit item 7 (61691f9): v9 relation packing stays within 11 KB groups."""
import json
import unittest

import pipeline as pl


class AuditItem7RelationPackingTests(unittest.TestCase):
    def test_v9_15kb_document_uses_focused_11kb_groups_instead_of_22kb_bundle(self):
        # 6 blocks of ~2.7 KB JSON each (~16 KB total, strictly between 11 KB and 22 KB).
        chunk = (
            "Исполнитель оказывает услуги Заказчику на основании настоящего договора. "
            "Заказчик оплачивает услуги в согласованный срок, приёмка оформляется актом. "
        ) * 10
        blocks = []
        pos = 0
        for i in range(6):
            text = f"{i + 1}. {chunk.strip()}"
            blocks.append({
                "id": f"b{i + 1:03}",
                "start": pos,
                "end": pos + len(text),
                "text": text,
                "title": f"Раздел {i + 1}",
                "summary": "Условия оказания услуг",
            })
            pos += len(text) + 2
        total_bytes = len(json.dumps(blocks, ensure_ascii=False).encode())
        self.assertGreater(total_bytes, 11000)
        self.assertLess(total_bytes, 22000)

        group_sizes = []

        def client(prompt, schema, **options):
            if schema == pl.PAIR_SCHEMA:
                return {"pairs": [
                    {"left_id": "b001", "right_id": "b002"},
                    {"left_id": "b003", "right_id": "b004"},
                    {"left_id": "b005", "right_id": "b006"},
                ]}, {}
            if schema == pl.RELATION_SCHEMA:
                payload = json.loads(prompt.split("<relation_blocks>\n", 1)[1].split("\n</relation_blocks>", 1)[0])
                group_sizes.append(len(json.dumps(payload, ensure_ascii=False).encode()))
                return {"relations": []}, {}
            raise AssertionError(f"Unexpected schema: {schema}")

        _, _, meta = pl.review_relations(
            blocks,
            client=client,
            deterministic_candidates=True,
            max_pairs=6,
            product_review=True,
        )
        self.assertNotEqual(meta["scope"], "all_blocks_in_one_call")
        self.assertGreater(len(group_sizes), 1)
        for size in group_sizes:
            self.assertLessEqual(size, 11000)


if __name__ == "__main__":
    unittest.main()
