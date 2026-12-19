# AUTO-GENERATED — DO NOT EDIT
import sys
if not getattr(sys, 'frozen', False):
    import argparse
    import ast
    import atexit
    import base64
    import builtins
    import contextlib
    import copy
    import csv
    import ctypes
    import cv2
    import datetime
    import difflib
    import errno
    import fcntl
    import gc
    import gettext
    import glob
    import hashlib
    import hmac
    import html
    import importlib
    import importlib.util
    import inspect
    import io
    import ipaddress
    import json
    import locale
    import logging
    import math
    import matplotlib.font_manager
    import matplotlib.pyplot
    import msvcrt
    import numpy
    import onnxruntime
    import os
    import os.path
    import platform
    import polib
    import psutil
    import pyautogui
    import pyclipper
    import pygit2
    import pyuac
    import queue
    import random
    import re
    import requests
    import secrets
    import shutil
    import signal
    import smtplib
    import soundcard
    import stat
    import string
    import struct
    import subprocess
    import sys
    import tempfile
    import threading
    import time
    import traceback
    import unicodedata
    import urllib.error
    import urllib.parse
    import urllib.request
    import uuid
    import vgamepad
    import warnings
    import weakref
    import webbrowser
    import websocket
    import win32api
    import win32clipboard
    import win32con
    import win32crypt
    import win32file
    import win32gui
    import win32ui
    import winreg
    import yaml
    import zipfile
    from PIL import Image, ImageDraw, ImageFont
    from PySide6 import QtCore
    from PySide6.QtCore import QAbstractAnimation, QAbstractListModel, QBuffer, QByteArray, QCoreApplication, QDate, QEasingCurve, QEvent, QEventLoop, QIODevice, QLocale, QMimeData, QModelIndex, QObject, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QRegularExpression, QRunnable, QSignalBlocker, QSize, QThread, QThreadPool, QTime, QTimer, QUrl, QVariantAnimation, Qt, Signal, Slot
    from PySide6.QtGui import QAction, QBrush, QCloseEvent, QColor, QCursor, QDesktopServices, QDrag, QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent, QEnterEvent, QFont, QFontDatabase, QFontMetrics, QGuiApplication, QHideEvent, QIcon, QImage, QImageReader, QInputMethodEvent, QIntValidator, QKeyEvent, QKeySequence, QLinearGradient, QMouseEvent, QMovie, QPaintEvent, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QRadialGradient, QResizeEvent, QShortcut, QShowEvent, QSyntaxHighlighter, QTextCharFormat, QTextCursor, QTextDocument, QValidator, QWheelEvent, QWindowStateChangeEvent, Qt
    from PySide6.QtMultimedia import QMediaPlayer
    from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkDiskCache, QNetworkReply, QNetworkRequest
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtWidgets import QAbstractButton, QAbstractItemView, QAbstractScrollArea, QApplication, QBoxLayout, QButtonGroup, QCheckBox, QComboBox, QCompleter, QDateEdit, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGraphicsDropShadowEffect, QGraphicsEffect, QGraphicsOpacityEffect, QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLayout, QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpacerItem, QSpinBox, QStackedWidget, QStyle, QStyleOptionViewItem, QStyledItemDelegate, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTextBrowser, QTimeEdit, QToolTip, QVBoxLayout, QWidget
    from abc import ABC, abstractmethod
    from collections import Counter, OrderedDict, deque
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
    from colorama import Fore, Style, init
    from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, TimeoutError
    from contextlib import ExitStack, contextmanager, suppress
    from contextvars import ContextVar
    from copy import copy, deepcopy
    from ctypes import wintypes
    from ctypes.wintypes import DWORD, HANDLE, RECT, SHORT, UINT, WCHAR, WORD
    from cv2.typing import MatLike
    from dataclasses import asdict, dataclass, field, fields, replace
    from datetime import date, datetime, time, timedelta, timezone
    from email.header import Header
    from email.mime.image import MIMEImage
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    from email.utils import formataddr
    from enum import Enum, IntEnum, StrEnum
    from functools import cached_property, lru_cache, partial, wraps
    from html import escape
    from importlib import import_module, metadata
    from io import BytesIO
    from logging import DEBUG
    from logging.handlers import TimedRotatingFileHandler
    from math import cos, gcd, isfinite, sin, tau
    from packaging import version
    from pathlib import Path, PurePosixPath, PureWindowsPath
    from pyautogui import screenshot
    from pygetwindow import Win32Window
    from pygit2 import Blob, Commit, Oid, Remote, RemoteCallbacks, Repository, Walker, discover_repository, init_repository, settings
    from pygit2.enums import CheckoutStrategy, ConfigLevel, ResetMode, SortMode
    from pynput import keyboard, mouse
    from pynput.keyboard import Controller, Key
    from pywintypes import error
    from qfluentwidgets import Action, BodyLabel, BreadcrumbBar, CaptionLabel, CardWidget, CheckBox, CheckableMenu, ColorDialog, ComboBox, Dialog, DisplayLabel, DoubleSpinBox, EditableComboBox, ExpandSettingCard, FlowLayout, FluentIcon, FluentIconBase, FluentStyleSheet, FluentThemeColor, FluentWindow, FlyoutViewBase, HorizontalFlipView, HorizontalSeparator, HyperlinkButton, HyperlinkCard, IconWidget, ImageLabel, IndeterminateProgressBar, IndicatorPosition, InfoBar, InfoBarIcon, InfoBarPosition, LargeTitleLabel, LineEdit, ListItemDelegate, ListWidget, MSFluentWindow, MaskDialogBase, MenuAnimationType, MessageBox, MessageBoxBase, NavigationBar, NavigationBarPushButton, NavigationInterface, NavigationItemPosition, NavigationTreeWidget, NavigationWidget, PasswordLineEdit, PillPushButton, PipsPager, PipsScrollButtonDisplayMode, Pivot, PixmapLabel, PlainTextEdit, PopUpAniStackedWidget, PrimaryPushButton, ProgressBar, ProgressRing, PushButton, PushSettingCard, RoundMenu, ScrollArea, SearchLineEdit, SegmentedWidget, SettingCard, SettingCardGroup, SimpleCardWidget, Slider, SpinBox, SplashScreen, SplitTitleBar, StrongBodyLabel, StyleSheetBase, SubtitleLabel, SwitchButton, TableWidget, TeachingTip, TeachingTipTailPosition, TextBrowser, TextEdit, Theme, TitleLabel, ToolButton, ToolTip, ToolTipFilter, ToolTipPosition, TransparentPushButton, TransparentTogglePushButton, TransparentToolButton, VBoxLayout, drawIcon, getFont, isDarkTheme, qconfig, qrouter, setCustomStyleSheet, setFont, setFontFamilies, setTheme, setThemeColor, themeColor
    from qfluentwidgets.common.animation import BackgroundAnimationWidget, ScaleSlideAnimation
    from qfluentwidgets.common.overload import singledispatchmethod
    from qfluentwidgets.common.smooth_scroll import SmoothMode
    from qfluentwidgets.components.navigation.pivot import PivotItem
    from qfluentwidgets.components.settings.expand_setting_card import GroupSeparator
    from qfluentwidgets.components.settings.setting_card import SettingIconWidget
    from qfluentwidgets.components.widgets.frameless_window import FramelessWindow
    from qfluentwidgets.components.widgets.teaching_tip import TeachTipBubble, TeachingTipManager
    from qfluentwidgets.window.stacked_widget import StackedWidget
    from qframelesswindow import FramelessDialog
    from random import random
    from scipy import signal
    from scipy.fft import irfft, next_fast_len, rfft
    from scipy.io import wavfile
    from scipy.io.wavfile import WavFileWarning
    from scipy.signal import butter, filtfilt, resample_poly
    from scipy.spatial import KDTree
    from shapely.geometry import Polygon
    from shiboken6 import isValid
    from soundcard.mediafoundation import SoundcardRuntimeWarning
    from threading import Event, Lock, RLock, Thread, get_ident
    from time import monotonic
    from types import ModuleType, TracebackType
    from typing import Any, Callable, ClassVar, Dict, IO, Iterable, List, Literal, NamedTuple, Optional, Protocol, TYPE_CHECKING, Tuple, Type, TypeVar, Union, cast
    from unittest.mock import patch
    from urllib.parse import urlencode, urljoin, urlparse, urlsplit
    from uuid import NAMESPACE_URL, uuid4, uuid5
    from yaml import CSafeLoader, SafeLoader
    from zipfile import BadZipFile, ZipFile
