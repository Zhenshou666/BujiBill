# -*- coding: utf-8 -*-
"""抖音 PDF 解析的回归测试。

用伪造的「文字片段」直接喂给 _rows_from_pages，不需要真的 PDF 文件，
但走的是和线上完全相同的切列 / 折行合并逻辑。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from billkit.adapters.douyin import _rows_from_pages   # noqa: E402

# 表头 8 列的 x 坐标（照真实 PDF 抄下来的）
HEAD = [
    (384.4, 54.0, "交易时间"), (384.4, 151.8, "交易对方"), (384.4, 251.0, "商品说明"),
    (384.4, 325.6, "收/支/其他"), (384.4, 390.9, "金额（元）"),
    (384.4, 475.1, "收/付款方式"), (384.4, 599.6, "交易单号"), (384.4, 728.6, "商家单号"),
]


class DouyinRowsTest(unittest.TestCase):
    def test_wrapped_counterparty_merges(self):
        """对方名折成两行时要拼回一个单元格，不能只留第一截。"""
        frags = HEAD + [
            (362.7, 31.7, "2026-11-17 14:11:34"),
            (362.7, 135.8, "丰巢网络技术有限"),
            (352.7, 165.8, "公司"),
            (362.7, 242.2, "1个月快递会员"),
            (362.7, 344.3, "支出"),
            (362.7, 411.2, "7.90"),
            (362.7, 497.4, "工商银行借记卡（8971）"),
            (362.7, 557.0, "2100012611170500095878"),
            (352.7, 612.5, "416457"),
            (362.7, 697.1, "2026111714113143404"),
            (352.7, 719.3, "3100000000319"),
        ]
        rows = _rows_from_pages([frags])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "丰巢网络技术有限公司")
        self.assertEqual(rows[0][3], "支出")
        self.assertEqual(rows[0][4], "7.90")

    def test_page_footer_is_ignored(self):
        """页脚「1/ 2」落在金额列，不能被拼进上一笔的金额里。"""
        frags = HEAD + [
            (362.7, 31.7, "2026-11-06 17:51:06"),
            (362.7, 135.8, "抖音电商"),
            (362.7, 242.2, "牛奶"),
            (362.7, 344.3, "支出"),
            (362.7, 411.2, "31.80"),
            (362.7, 497.4, "抖音月付"),
            (362.7, 557.0, "2105012611060505"),
            (362.7, 697.1, "2001062611060707"),
            (410.5, 410.5, "1/  2"),
        ]
        rows = _rows_from_pages([frags])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][4], "31.80", "页脚被拼进金额了")

    def test_same_second_two_rows_not_swallowed(self):
        """同一秒的两笔要各算一行（折行合并不能跨记录误吞）。"""
        frags = HEAD + [
            (362.7, 31.7, "2026-11-06 17:51:06"),
            (362.7, 135.8, "抖音生活服务"),
            (362.7, 344.3, "支出"),
            (362.7, 411.2, "36.80"),
            (362.7, 497.4, "抖音月付"),
            (362.7, 557.0, "A1"), (362.7, 697.1, "B1"),
            (331.3, 31.7, "2026-11-06 17:51:06"),
            (331.3, 135.8, "抖音电商"),
            (331.3, 344.3, "支出"),
            (331.3, 411.2, "31.80"),
            (331.3, 497.4, "抖音月付"),
            (331.3, 557.0, "A2"), (331.3, 697.1, "B2"),
        ]
        rows = _rows_from_pages([frags])
        self.assertEqual(len(rows), 2)
        self.assertEqual([r[4] for r in rows], ["36.80", "31.80"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
