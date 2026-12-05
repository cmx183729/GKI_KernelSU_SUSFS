#!/usr/bin/env python3
"""在应用 SUSFS 前适配不同 GKI 源码的补丁上下文。"""

import re
import sys
from pathlib import Path


def resize_hunk(hunk, delta):
    """变更公共上下文后，同步调整 hunk 两侧的行数。"""
    return re.sub(
        r"^(@@ -\d+,)(\d+)( \+\d+,)(\d+)( @@)",
        lambda m: f"{m[1]}{int(m[2]) + delta}{m[3]}{int(m[4]) + delta}{m[5]}",
        hunk,
        count=1,
    )


def adjust_patch(patch, kernel_version):
    sections = re.split(r"(?=^diff --git )", patch, flags=re.MULTILINE)
    for i, section in enumerate(sections):
        if kernel_version in {"5.10", "5.15"} and section.startswith(
            "diff --git a/fs/stat.c b/fs/stat.c\n"
        ):
            # LTS 已回移 vfs_getattr 失败时的提前退出；补丁应在检查通过后处理 stat。
            source_before = "\terror = vfs_getattr(&path, stat, request_mask, flags);\n"
            source_guard = "\tif (error)\n\t\tgoto out_path;\n"
            source = Path("fs/stat.c")
            before = " " + source_before
            guard = "".join(" " + line for line in source_guard.splitlines(keepends=True))
            context = before + guard
            if source.is_file() and source_before + source_guard in source.read_text():
                hunks = re.split(r"(?=^@@ )", section, flags=re.MULTILINE)
                for j, hunk in enumerate(hunks):
                    if hunk.startswith("@@ ") and before in hunk and guard not in hunk:
                        hunks[j] = resize_hunk(hunk.replace(before, context, 1), 2)
                sections[i] = "".join(hunks)
        elif section.startswith("diff --git a/scripts/kallsyms.c b/scripts/kallsyms.c\n"):
            source = Path("scripts/kallsyms.c")
            if kernel_version == "6.1" and source.is_file() and not re.search(
                r'"lto-clang",\s+no_argument', source.read_text()
            ):
                # 早期 6.1 没有 --lto-clang；保留目标树原有的参数，不引入它。
                option = ' \t\t\t{"lto-clang",       no_argument, &lto_clang,       1},\n'
                hunks = re.split(r"(?=^@@ )", section, flags=re.MULTILINE)
                for j, hunk in enumerate(hunks):
                    if hunk.startswith("@@ ") and option in hunk:
                        hunks[j] = resize_hunk(hunk.replace(option, "", 1), -1)
                    elif hunk.startswith("@@ ") and "+static int ksu_susfs_symbol_hide;" in hunk:
                        hunks[j] = hunk.replace(" [--lto-clang]", "")
                sections[i] = "".join(hunks)
            elif kernel_version in {"6.6", "6.12"}:
                # 新增循环在原有 p 的声明之前，使用独立的循环变量。
                sections[i] = section.replace(
                    "+\t\tfor (p = ksu_susfs_prefixes; *p; p++)\n",
                    "+\t\tfor (const char * const *p = ksu_susfs_prefixes; *p; p++)\n",
                )
    return "".join(sections)


def main():
    patch_path = Path(sys.argv[1])
    original = patch_path.read_bytes().decode("utf-8", errors="surrogateescape")
    adjusted = adjust_patch(original, sys.argv[2])
    if adjusted != original:
        patch_path.write_bytes(adjusted.encode("utf-8", errors="surrogateescape"))
        print("已适配 SUSFS 的 stat 或 kallsyms 补丁上下文")


if __name__ == "__main__":
    main()
