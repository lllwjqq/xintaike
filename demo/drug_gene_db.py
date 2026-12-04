# -*- coding: utf-8 -*-
"""药物基因数据库（心泰科 2026-11-19 提供）加载与索引。

数据形态：5 个 xlsx，单 sheet，共约 1022 行有效记录
   大类 | 分类 | 药物 | 基因 | 位点 | 染色体位置 | 突变 | 证据等级 | 基因型 | 等位基因 | 代谢/疗效/不良反应

已知数据特征（决定用法）：
- 结论列只有 73% 有值 → 只能"有则用"，不得假定每个位点都有结论；
- 同一 (药物,基因,位点,基因型) 有 13 个键存在多个结论（组合表，如华法林需结合 VKORC1）
  → 不能据此判定报告"错"，只能标记"库中记录不唯一"；
- 基因列存在整列为空的情况（如氯噻酮 rs200148）→ 不得凭空继承上一行基因；
- 等位基因（星号命名）仅 24% 填充 → 不作为匹配依据。

边界：数据库是"知识"，报告是"事实"。不得用库反推本人的结论。
"""
import collections
import pathlib

import openpyxl

from enums import classify_conclusion

DB_ROOT_DEFAULT = pathlib.Path(__file__).parent.parent / "药物基因数据库"

COLS = ["编号", "大类", "分类", "药物", "基因", "位点", "染色体位置",
        "突变", "证据等级", "基因型", "等位基因", "结论"]
FILES = ["降压药数据库.xlsx", "降糖药数据库.xlsx", "降脂数据库.xlsx",
         "抗血栓数据库.xlsx", "其他药物数据库.xlsx"]


def _s(v):
    return "" if v is None else str(v).strip()


class DrugGeneDB:
    def __init__(self, root=None):
        self.root = pathlib.Path(root or DB_ROOT_DEFAULT)
        self.rows = []
        self.by_drug = {}       # 药物 -> {"categories","genes","loci"}
        self.by_gene = {}       # 基因 -> {"loci","drugs"}
        self.by_locus = {}      # 位点 -> {"genes","drugs","chrom","mutation","evidence"}
        self.by_key = {}        # (药物,基因,位点,基因型) -> 结论集合
        self.by_dlg = {}        # (药物,位点,基因型) -> 结论集合（忽略基因，兼容报告"未标注"）
        self.vocab = collections.Counter()
        self.loaded = False

    # ---------------- 加载
    def load(self):
        if self.loaded:
            return self
        if not self.root.exists():
            return self
        for name in FILES:
            f = self.root / name
            if not f.exists():
                continue
            self._load_file(f)
        self._build_index()
        self.loaded = True
        return self

    def _load_file(self, path):
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        try:
            it = wb.worksheets[0].iter_rows(values_only=True)
            next(it, None)
            prev_drug = prev_gene = prev_cat = ""
            for raw in it:
                if not raw:
                    continue
                vals = list(raw) + [None] * (12 - len(raw))
                drug, gene, locus = _s(vals[3]), _s(vals[4]), _s(vals[5])
                if not drug or not locus:
                    continue
                # 处理合并单元格造成的空值：仅当本行明显是上一条的延续时向下填充
                if not gene and locus.startswith("rs") and drug:
                    gene = ""            # 保持"未标注"，不继承上一行基因（避免编造）
                row = {
                    "大类": _s(vals[1]) or prev_cat,
                    "分类": _s(vals[2]),
                    "药物": drug,
                    "基因": gene,
                    "位点": locus,
                    "染色体位置": _s(vals[6]),
                    "突变": _s(vals[7]),
                    "证据等级": _s(vals[8]),
                    "基因型": _s(vals[9]),
                    "等位基因": _s(vals[10]),
                    "结论": _s(vals[11]),
                    "来源": path.stem,
                }
                prev_drug, prev_gene, prev_cat = drug, gene, row["大类"]
                self.rows.append(row)
        finally:
            wb.close()

    def _build_index(self):
        self.by_drug.clear()
        self.by_gene.clear()
        self.by_locus.clear()
        self.by_key.clear()
        self.vocab.clear()
        for r in self.rows:
            drug, gene, locus, geno, concl = (r["药物"], r["基因"], r["位点"],
                                              r["基因型"], r["结论"])
            d = self.by_drug.setdefault(drug, {"categories": set(), "genes": set(), "loci": []})
            d["categories"].add(r["大类"])
            if gene:
                d["genes"].add(gene)
            if (gene, locus) not in d["loci"]:
                d["loci"].append((gene, locus))
            if gene:
                g = self.by_gene.setdefault(gene, {"loci": set(), "drugs": set()})
                g["loci"].add(locus)
                g["drugs"].add(drug)
            loc = self.by_locus.setdefault(locus, {"genes": set(), "drugs": set()})
            if gene:
                loc["genes"].add(gene)
            loc["drugs"].add(drug)
            if r["染色体位置"] and "chrom" not in loc:
                loc["chrom"] = r["染色体位置"]
            if r["突变"] and "mutation" not in loc:
                loc["mutation"] = r["突变"]
            if r["证据等级"] and "evidence" not in loc:
                loc["evidence"] = r["证据等级"]
            if geno:
                self.by_key.setdefault((drug, gene, locus, geno), set()).add(concl)
                self.by_dlg.setdefault((drug, locus, geno), set()).add(concl)
            if concl:
                self.vocab[concl] += 1

    # ---------------- 查询
    def drug_info(self, drug):
        info = self.by_drug.get(drug)
        if not info:
            return None
        genes = sorted(info["genes"])
        return {
            "drug": drug,
            "categories": sorted(info["categories"]),
            "genes": genes,
            "loci": [{"gene": g, "locus": l} for g, l in info["loci"]],
        }

    def gene_info(self, gene):
        info = self.by_gene.get(gene)
        if not info:
            return None
        return {"gene": gene, "loci": sorted(info["loci"]),
                "drugs": sorted(info["drugs"])}

    def rows_for(self, locus=None, gene=None, drug=None, limit=3):
        """取原始记录行（供"依据"引用，与生成时同一份数据）。"""
        out = []
        for r in self.rows:
            if locus and r.get("位点") != locus:
                continue
            if gene and r.get("基因") != gene:
                continue
            if drug and r.get("药物") != drug:
                continue
            if not (r.get("结论") or r.get("基因型")):
                continue
            out.append(r)
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def format_row(row):
        """把一条数据库记录排成用户能读的一行。"""
        parts = [row.get("药物", ""), row.get("基因", ""), row.get("位点", ""),
                 row.get("基因型", "")]
        txt = " ｜ ".join(p for p in parts if p)
        if row.get("结论"):
            txt += f" → {row['结论']}"
        if row.get("证据等级"):
            txt += f"（证据等级 {row['证据等级']}）"
        return txt

    def locus_info(self, locus):
        info = self.by_locus.get(locus)
        if not info:
            return None
        return {"locus": locus, "genes": sorted(info["genes"]),
                "drugs": sorted(info["drugs"]),
                "chrom": info.get("chrom", ""),
                "mutation": info.get("mutation", ""),
                "evidence": info.get("evidence", "")}

    def lookup(self, drug, gene, locus, genotype):
        """返回 {"row_exists","conclusions","ambiguous"}。

        row_exists 表示库里有没有这条记录（可能有记录但结论为空，占 27%）。
        """
        geno = (genotype or "").strip()
        cands = self.by_key.get((drug, gene or "", locus, geno))
        if not cands:
            cands = self.by_key.get((drug, "", locus, geno))     # 库中基因未标注
        if not cands:
            cands = self.by_dlg.get((drug, locus, geno))          # 报告基因未标注
        if not cands:
            return {"row_exists": False, "conclusions": [], "ambiguous": False}
        concl = {c for c in cands if c}
        return {"row_exists": True, "conclusions": sorted(concl),
                "ambiguous": len(concl) > 1}

    def gene_for_locus(self, drug, locus):
        """报告基因列为空时，用库补全（仅当唯一）。"""
        genes = set()
        for r in self.rows:
            if r["药物"] == drug and r["位点"] == locus and r["基因"]:
                genes.add(r["基因"])
        if len(genes) == 1:
            return genes.pop()
        return None

    def check_rows(self, drugs):
        """解析结果交叉校验（只校验，不判错）。

        分类：
          matched      库中结论与报告一致
          ambiguous    库中同一键有多个结论（组合表，不可比）
          aggregated   报告把多个位点汇总成同一结论（单倍型聚合，不可逐点比对）
          no_conclusion 库中有该位点记录但结论为空（27% 记录如此）
          not_found    库中无该 (药物,位点,基因型) 记录
          mismatched   单值可比但不一致（仅记录，不判报告错误）
        """
        # 先识别"单倍型聚合"：同一药物同一基因下多个位点给出完全相同的结论
        agg_keys = set()
        for d in drugs:
            by_gene = {}
            for loc in d["loci"]:
                by_gene.setdefault(loc.get("gene") or "", []).append(loc.get("conclusion"))
            for gene, concls in by_gene.items():
                if len(concls) > 1 and len(set(concls)) == 1 and concls[0]:
                    agg_keys.add((d["name"], gene))

        out = {"checked": 0, "matched": 0, "ambiguous": 0, "aggregated": 0,
               "no_conclusion": 0, "mismatched": [], "unknown": []}
        for d in drugs:
            for loc in d["loci"]:
                out["checked"] += 1
                res = self.lookup(d["name"], loc.get("gene"), loc["locus"], loc.get("genotype"))
                if not res["row_exists"]:
                    out["unknown"].append(f'{d["name"]}/{loc["locus"]}')
                    continue
                if not res["conclusions"]:
                    out["no_conclusion"] += 1
                    continue
                if res["ambiguous"]:
                    out["ambiguous"] += 1
                    continue
                if (d["name"], loc.get("gene") or "") in agg_keys:
                    out["aggregated"] += 1
                    continue
                db_label = classify_conclusion(res["conclusions"][0])
                rep_label = classify_conclusion(loc.get("conclusion") or "")
                if db_label and rep_label and db_label["label"] != rep_label["label"]:
                    out["mismatched"].append({
                        "where": f'{d["name"]}/{loc.get("gene")}/{loc["locus"]}/{loc.get("genotype")}',
                        "report": loc.get("conclusion"),
                        "db": res["conclusions"][0],
                    })
                else:
                    out["matched"] += 1
        return out

    def stats(self):
        return {
            "rows": len(self.rows),
            "drugs": len(self.by_drug),
            "genes": len(self.by_gene),
            "loci": len(self.by_locus),
            "conclusion_vocab": len(self.vocab),
        }


_DB = None


def get_db():
    """进程级单例。"""
    global _DB
    if _DB is None:
        _DB = DrugGeneDB().load()
    return _DB
