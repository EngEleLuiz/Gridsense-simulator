"""The ``--bdgd-*`` command-line options shared by the scripts that build a feeder from a BDGD export.

``scripts/run_hosting_capacity_study.py`` and ``scripts/validate_bdgd_against_opendss.py`` take the
same options with the same meaning; defining them once keeps the two in step.
"""

from __future__ import annotations

import argparse

from .builder import BuildOptions

STUDY_SOURCE_HELP = (
    "BDGD export (directory of CSV/Parquet layers, or .gdb/.gpkg): build the LV network of "
    "each --bdgd-transformer in process and study them all. Excludes --network/--network-file.")


def add_bdgd_source_arguments(parser: argparse.ArgumentParser, *, source_help: str = STUDY_SOURCE_HELP) -> None:
    """Add ``--bdgd-source`` and the ``--bdgd-*`` options that go with it to ``parser``."""
    parser.add_argument("--bdgd-source", default=None, metavar="PATH", help=source_help)
    parser.add_argument("--bdgd-transformer", action="append", default=[], metavar="ID",
                        help="With --bdgd-source: transformer id (COD_ID); repeatable. Default: every transformer.")
    parser.add_argument("--bdgd-mv-kv", type=float, default=None,
                        help="With --bdgd-source (required): primary voltage, kV line-to-line.")
    parser.add_argument("--bdgd-lv-kv", type=float, default=0.38,
                        help="With --bdgd-source: secondary voltage, kV line-to-line.")
    parser.add_argument("--bdgd-load-factor", type=float, default=None,
                        help="With --bdgd-source: mean / peak demand when no typical curve applies.")
    parser.add_argument("--bdgd-vk-percent", type=float, default=None,
                        help="With --bdgd-source: transformer short-circuit voltage when the data has none.")
    parser.add_argument("--bdgd-source-label", default="BDGD export",
                        help="With --bdgd-source: origin text stored in the network citation.")
    parser.add_argument("--bdgd-keep-ids", action="store_true",
                        help="With --bdgd-source: name feeders and buses by their BDGD ids instead of a hash "
                             "(local use only).")


def build_options_from_args(args: argparse.Namespace) -> BuildOptions:
    """The converter options named by the ``--bdgd-*`` arguments."""
    return BuildOptions(mv_kv=args.bdgd_mv_kv, lv_kv=args.bdgd_lv_kv, load_factor=args.bdgd_load_factor,
                        vk_percent=args.bdgd_vk_percent, keep_ids=args.bdgd_keep_ids)


__all__ = ["STUDY_SOURCE_HELP", "add_bdgd_source_arguments", "build_options_from_args"]
