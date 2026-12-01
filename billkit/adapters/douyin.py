# -*- coding: utf-8 -*-
"""抖音支付解析。

抖音导出的是 **PDF**（不是 csv/xlsx），文件名长这样：

    dy_202612011039540510002800783002392.pdf

内容是一张固定列宽的表格，没有逗号也没有制表符，纯文本按行读会串在一起：

    2026-11-17 19:51:16 丰巢网络技术有限
    公司
    1个月快递会员 收入 7.90 退款 210002261117050008700528
    6457

所以这里不按字符切，而是**按 PDF 里的文字坐标切列**：
先读表头那行的 x 坐标，算出各列边界；再把每个文字片段按 x 分到列里；
一个「交易时间」单元格为空的行，是上一行折行出来的，要并回去。

好处是不依赖任何版式猜测，只要抖音不改列位置就一直能用；
坏处是只能读得懂带文字层的 PDF（扫描件不行，会直接报错让人另想办法）。
"""
from __future__ import annotations

import io
import re

import pandas as pd

from ..models import Channel, Kind
from .base import BillAdapter

HEADER = ["交易时间", "交易对方", "商品说明", "收/支/其他", "金额（元）", "收/付款方式",
          "交易单号", "商家单号"]

_TS = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_Y_TOL = 2.5          # 同一行的 y 容差


class DouyinAdapter(BillAdapter):
    channel = Channel.DOUYIN

    # ---------------------------------------------------------- 读取
    def read(self, raw: bytes) -> pd.DataFrame:
        if raw[:5] != b"%PDF-":
            return super().read(raw)         # 万一以后给的是 csv，走通用路径
        rows = _pdf_rows(raw)
        if not rows:
            raise ValueError(
                "这个 PDF 里没读到表格文字。可能是扫描件或截图导出的版本，"
                "这种读不了 —— 可以在抖音里换成「下载流水文件」再试一次。"
            )
        return pd.DataFrame(rows, columns=HEADER)

    # ---------------------------------------------------------- 解析
    def postprocess(self, txn, row: pd.Series):
        # 「收/付款方式」写「退款」的行，是退款单独记的一笔
        if "退款" in (txn.pay_method or ""):
            txn.kind = Kind.REFUND
            txn.category = "退款"
            txn.raw_category = "退款"
            return txn

        # 抖音有些行不带商品说明，对方名就是全部信息
        if not txn.product and txn.counterparty:
            txn.product = ""
        return txn


# ------------------------------------------------------------ PDF 解析

def _fragments(page) -> list[tuple[float, float, str]]:
    """把一页拆成 (y, x, 文本) 片段。y 是从下往上算的，越大越靠上。"""
    out: list[tuple[float, float, str]] = []

    def visit(text, cm, tm, font_dict, font_size):
        if text and text.strip():
            out.append((float(tm[5]), float(tm[4]), text.strip()))

    page.extract_text(visitor_text=visit)
    return out


def _edges(header_frags: list[tuple[float, float, str]]) -> list[float]:
    """表头各列左边界两两取中点，就是切列的分界线。"""
    xs = sorted(x for _, x, t in header_frags if t in HEADER)
    return [(xs[i] + xs[i + 1]) / 2 for i in range(len(xs) - 1)]


def _bucket(x: float, edges: list[float]) -> int:
    for i, e in enumerate(edges):
        if x < e:
            return i
    return len(edges)


def _lines(frags) -> list[list[tuple[float, str]]]:
    """按 y 聚成视觉行，行内按 x 从左到右。"""
    frags = sorted(frags, key=lambda f: (-f[0], f[1]))
    lines: list[list[tuple[float, str]]] = []
    cur: list[tuple[float, str]] = []
    cur_y: float | None = None
    for y, x, t in frags:
        if cur_y is None or abs(y - cur_y) <= _Y_TOL:
            cur.append((x, t))
            if cur_y is None:
                cur_y = y
        else:
            lines.append(cur)
            cur = [(x, t)]
            cur_y = y
    if cur:
        lines.append(cur)
    return [sorted(ln) for ln in lines]


def _pdf_rows(raw: bytes) -> list[list[str]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    return _rows_from_pages([_fragments(p) for p in reader.pages])


def _rows_from_pages(pages: list[list[tuple[float, float, str]]]) -> list[list[str]]:
    """把每页的文字片段还原成表格行。单独抽出来是为了能用假数据做单元测试。"""
    records: list[list[str]] = []
    edges: list[float] | None = None

    for frags in pages:
        if not frags:
            continue

        header = [f for f in frags if f[2] in HEADER]
        if len(header) >= len(HEADER) - 1:
            edges = _edges(header)
        if edges is None:
            # 第一页就该有表头；没有说明这不是抖音流水
            continue

        for line in _lines(frags):
            cells = [""] * len(HEADER)
            for x, t in line:
                cells[_bucket(x, edges)] += t

            first = cells[0].strip()
            # 页脚「1/ 2」正好落在金额那一列，会被当成上一笔的折行拼到金额后面，
            # 结果 parse_amount 失败、整笔被丢掉。这里先把它认出来扔掉。
            if re.fullmatch(r"\d+\s*/\s*\d+", "".join(cells).strip()):
                continue
            if _TS.match(first):
                records.append([c.strip() for c in cells])
            elif records and first == "" and any(cells[1:]):
                # 折行：并回上一笔（单元格里直接接上）
                prev = records[-1]
                for i in range(1, len(HEADER)):
                    if cells[i]:
                        prev[i] += cells[i].strip()

    return records


__all__ = ["DouyinAdapter"]
