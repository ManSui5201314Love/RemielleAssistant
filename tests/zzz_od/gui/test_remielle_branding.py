"""对外品牌与现有配置、启动参数的兼容性。"""
import argparse

import pytest

from one_dragon.base.config.notify_config import NotifyConfig
from one_dragon.envs.env_config import EnvConfig
from one_dragon.envs.project_config import ProjectConfig
from one_dragon.envs.repo_config import RepoConfig
from one_dragon.launcher.exe_launcher import ExeLauncher


@pytest.mark.parametrize('title', [None, '一条龙运行通知', '我自己的运行通知'])
def test_notification_brand_does_not_overwrite_custom_or_saved_title(title):
    config = NotifyConfig.__new__(NotifyConfig)
    config.data = {} if title is None else {'title': title}
    original = config.data.copy()

    assert config.title == ('我自己的运行通知' if title == '我自己的运行通知' else '蕾米埃尔小助手运行通知')
    assert config.data == original


@pytest.mark.parametrize('flag', ['-o', '--run', '--onedragon'])
def test_launcher_new_and_legacy_run_flags_keep_same_behavior(flag):
    parser = argparse.ArgumentParser()
    ExeLauncher('蕾米埃尔小助手', 'test').add_custom_arguments(parser)

    assert parser.parse_args([flag]).onedragon is True
    assert parser.parse_args([]).onedragon is False
    assert '--onedragon' not in parser.format_help()


def test_bundled_brand_and_code_source_keep_resource_compatibility():
    project = ProjectConfig(prefer_bundled_config=True)
    repo = RepoConfig(prefer_bundled_config=True)

    assert project.project_name == 'RemielleAssistant'
    assert project.display_name == '蕾米埃尔小助手'
    assert project.launcher_asset_prefix == 'RemielleAssistant'
    assert project.env_resource_name == 'ZenlessZoneZero-OneDragon'
    assert project.env_archive_name == 'ZenlessZoneZero-OneDragon-Environment.zip'
    assert project.github_homepage == 'https://github.com/ManSui5201314Love/RemielleAssistant'
    assert repo.primary_branch == 'main'
    assert all(item.url == f'{project.github_homepage}.git' for item in repo.repositories)
    assert all(region.repository_id == 'github' for region in repo.regions)
    urls = repo.get_resource_asset_urls('env', 'latest', project.env_archive_name)
    assert urls and all('RemielleAssistant' not in url for url in urls.values())


@pytest.mark.parametrize(('saved', 'custom', 'expected'), [
    ('test', False, 'main'),
    ('main', False, 'main'),
    ('feature/local', True, 'feature/local'),
    ('test', True, 'test'),
])
def test_old_standard_branch_falls_back_without_overwriting_custom_branch(saved, custom, expected):
    config = EnvConfig.__new__(EnvConfig)
    config.repo_config = RepoConfig(prefer_bundled_config=True)
    config.data = {'git_branch': saved, 'custom_git_branch': custom}
    original = config.data.copy()

    assert config.git_branch == expected
    assert config.data == original
