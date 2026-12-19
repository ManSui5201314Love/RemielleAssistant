"""离线验证下载摘要、旧文件保护及解压失败不会被报为成功。"""
import hashlib
import io
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZIP_STORED, ZipFile, ZipInfo

import pytest

from one_dragon.base.web.common_downloader import (
    CommonDownloader,
    CommonDownloaderParam,
)
from one_dragon.base.web.zip_downloader import ZipDownloader
from one_dragon.utils import file_utils, http_utils


class Response(io.BytesIO):
    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.headers = {'Content-Length': str(len(data))}


def fake_network(monkeypatch: pytest.MonkeyPatch, content: bytes) -> Mock:
    opener = Mock()
    opener.open.return_value = Response(content)
    monkeypatch.setattr(http_utils.urllib.request, 'build_opener', lambda *_args: opener)
    return opener


def test_bad_digest_preserves_previous_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / 'model.zip'
    target.write_bytes(b'previous working archive')
    fake_network(monkeypatch, b'changed bytes')
    events = []
    assert not http_utils.download_file('https://example.invalid/model.zip', str(target),
                                        expected_sha256=hashlib.sha256(b'original file').hexdigest(),
                                        status_callback=events.append)
    assert target.read_bytes() == b'previous working archive'
    assert events[-1].phase == 'failed'
    assert 'SHA-256' in events[-1].message
    assert list(tmp_path.iterdir()) == [target]


def test_verified_download_is_committed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = b'known resource'
    target = tmp_path / 'model.zip'
    fake_network(monkeypatch, data)
    assert http_utils.download_file('https://example.invalid/model.zip', str(target),
                                    expected_sha256=hashlib.sha256(data).hexdigest(), expected_size=len(data))
    assert target.read_bytes() == data


@pytest.mark.parametrize('digest', ['', 'bad', 'x' * 64])
def test_invalid_required_hash_stops_before_network(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, digest: str) -> None:
    opener = fake_network(monkeypatch, b'anything')
    param = CommonDownloaderParam(str(tmp_path), 'model.zip', {'github': 'https://example.invalid/file'},
                                  expected_sha256=digest, require_integrity=True)
    assert not ZipDownloader(param).download()
    opener.open.assert_not_called()


@pytest.mark.parametrize('entry', ['../escape.txt', '/absolute.txt', 'a/../../escape.txt', 'C:/escape.txt', 'a\\escape.txt', 'CON.txt'])
def test_unsafe_archive_preserves_target(tmp_path: Path, entry: str) -> None:
    archive = tmp_path / 'data.zip'
    output = tmp_path / 'out'
    output.mkdir()
    (output / 'keep.txt').write_text('user content')
    with ZipFile(archive, 'w') as stream:
        stream.writestr('keep.txt', 'replacement')
        info = ZipInfo()
        info.filename = entry  # 避免 Windows ZipInfo 构造器提前把反斜杠规范化。
        stream.writestr(info, 'bad')
    assert not file_utils.unzip_file(str(archive), str(output))
    assert (output / 'keep.txt').read_text() == 'user content'
    assert sorted(p.name for p in output.iterdir()) == ['keep.txt']


def test_corrupt_crc_is_checked_before_overwrite(tmp_path: Path) -> None:
    archive = tmp_path / 'data.zip'
    output = tmp_path / 'out'
    output.mkdir()
    (output / 'first.txt').write_text('old')
    with ZipFile(archive, 'w', compression=ZIP_STORED) as stream:
        stream.writestr('first.txt', 'new')
        stream.writestr('model.onnx', 'unique-data-for-crc')
    archive.write_bytes(archive.read_bytes().replace(b'unique-data-for-crc', b'broken-data-for-crc'))
    assert not file_utils.unzip_file(str(archive), str(output))
    assert (output / 'first.txt').read_text() == 'old'
    assert not (output / 'model.onnx').exists()


def test_missing_required_file_never_partially_installs(tmp_path: Path) -> None:
    archive = tmp_path / 'data.zip'
    output = tmp_path / 'out'
    with ZipFile(archive, 'w') as stream:
        stream.writestr('labels.csv', 'only labels')
    assert not file_utils.unzip_file(str(archive), str(output), required_files=['model.onnx', 'labels.csv'])
    assert not (output / 'labels.csv').exists()


def test_zip_downloader_propagates_extract_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = tmp_path / 'data.zip'
    archive.write_bytes(b'corrupt archive')
    required = tmp_path / 'model.onnx'
    downloader = ZipDownloader(CommonDownloaderParam(str(tmp_path), archive.name,
                                                     check_existed_list=[str(required)]))
    monkeypatch.setattr(file_utils, 'unzip_file', lambda **_kwargs: False)
    assert not downloader.unzip()
    assert not required.exists()


def test_failed_commit_restores_all_previous_resource_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = tmp_path / 'data.zip'
    output = tmp_path / 'out'
    output.mkdir()
    for name in ('a.onnx', 'b.csv'):
        (output / name).write_text(f'old {name}')
    with ZipFile(archive, 'w') as stream:
        stream.writestr('a.onnx', 'new model')
        stream.writestr('b.csv', 'new labels')
    replace = file_utils.os.replace

    def fail_second(source: object, target: object) -> None:
        if Path(source).name == 'b.csv' and Path(target).parent == output and 'backup' not in Path(source).parts:
            raise PermissionError('commit blocked')
        replace(source, target)

    monkeypatch.setattr(file_utils.os, 'replace', fail_second)
    assert not file_utils.unzip_file(str(archive), str(output), required_files=['a.onnx', 'b.csv'])
    assert (output / 'a.onnx').read_text() == 'old a.onnx'
    assert (output / 'b.csv').read_text() == 'old b.csv'


def test_failed_extraction_cannot_succeed_due_to_old_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    required = tmp_path / 'model.onnx'
    required.write_bytes(b'old model')
    archive = tmp_path / 'data.zip'
    archive.write_bytes(b'new archive')
    downloader = ZipDownloader(CommonDownloaderParam(str(tmp_path), archive.name, check_existed_list=[str(required)]))
    monkeypatch.setattr(CommonDownloader, 'download', lambda *_args, **_kwargs: True)
    monkeypatch.setattr(file_utils, 'unzip_file', lambda **_kwargs: False)
    assert not downloader.download(skip_if_existed=False)
    assert required.read_bytes() == b'old model'


def test_cancel_after_download_never_extracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    downloader = ZipDownloader(CommonDownloaderParam(str(tmp_path), 'model.zip', check_existed_list=[str(tmp_path / 'model.onnx')]))
    signal = {'signal': None}
    def downloaded(*_args: object, **_kwargs: object) -> bool:
        signal['signal'] = 'cancel'
        return True
    monkeypatch.setattr(CommonDownloader, 'download', downloaded)
    extract = Mock()
    monkeypatch.setattr(downloader, 'unzip', extract)
    assert not downloader.download(progress_signal=signal)
    extract.assert_not_called()


@pytest.mark.parametrize('empty', [True, False])
def test_directory_or_empty_file_is_not_an_installed_resource(tmp_path: Path, empty: bool) -> None:
    resource = tmp_path / 'model.onnx'
    if empty:
        resource.touch()
    else:
        resource.mkdir()
    assert not CommonDownloader(CommonDownloaderParam(str(tmp_path), 'data.zip', check_existed_list=[str(resource)])).is_file_existed()


def test_declared_default_models_and_ocr_have_trusted_pins() -> None:
    import yaml

    from one_dragon.base.matcher.ocr.onnx_ocr_matcher import DEFAULT_OCR_MODEL_NAME
    from one_dragon.base.web.resource_integrity import get_resource_integrity
    root = Path(__file__).resolve().parents[3]
    data = yaml.safe_load((root / 'config/repository.yml').read_text(encoding='utf-8'))
    for definition in data['resource_download']['models'].values():
        pin = get_resource_integrity(definition['default'] + '.zip')
        assert pin and len(pin.sha256) == 64 and pin.size > 0
    assert get_resource_integrity(DEFAULT_OCR_MODEL_NAME + '.zip')
    assert get_resource_integrity('unknown-model.zip') is None


def test_legacy_model_unpack_entry_checks_archive_digest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from one_dragon.yolo.onnx_model_loader import OnnxModelLoader
    archive = tmp_path / 'model.zip'
    with ZipFile(archive, 'w') as stream:
        stream.writestr('model.onnx', 'untrusted model')
    loader = object.__new__(OnnxModelLoader)
    loader.model_name = 'yolov8n-640-flash-20250921'
    loader.model_dir_path = str(tmp_path / 'out')
    unpack = Mock(return_value=True)
    monkeypatch.setattr(file_utils, 'unzip_file', unpack)
    with pytest.raises(ValueError, match='校验'):
        loader.unzip_model(str(archive))
    unpack.assert_not_called()
