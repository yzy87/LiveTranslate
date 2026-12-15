"""PyInstaller 進入點（打包後的 LiveTranslate.exe / LiveTranslate-cli.exe）。"""
import multiprocessing
import sys

from livetranslate.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
