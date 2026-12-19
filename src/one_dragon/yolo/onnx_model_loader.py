import hashlib
import os
from pathlib import Path

import onnxruntime as ort

from one_dragon.base.web.common_downloader import CommonDownloaderParam
from one_dragon.base.web.resource_integrity import get_resource_integrity
from one_dragon.base.web.zip_downloader import ZipDownloader
from one_dragon.utils import file_utils, gpu_executor
from one_dragon.yolo.log_utils import log

_GH_PROXY_URL = 'https://ghfast.top'


class OnnxModelLoader:

    def __init__(self,
                 model_name: str,
                 model_download_url: str,
                 model_parent_dir_path: str = os.path.abspath(__file__),  # 默认使用本文件的目录
                 gh_proxy: bool = True,
                 gh_proxy_url: str = _GH_PROXY_URL,
                 personal_proxy: str | None = '',
                 gpu: bool = False,
                 backup_model_name: str | None = None,
                 ):
        self.model_name: str = model_name
        self.backup_model_name: str = backup_model_name  # 备用模型 默认在本地一定有的模型 在新模型无法下载使用时使用
        self.model_download_url: str = model_download_url  # 模型下载地址
        self.model_parent_dir_path: str = model_parent_dir_path
        self.model_dir_path = os.path.join(self.model_parent_dir_path, self.model_name)
        self.gh_proxy: bool = gh_proxy
        self.gh_proxy_url: str = gh_proxy_url
        self.personal_proxy: str | None = personal_proxy
        self.gpu: bool = gpu  # 是否使用GPU加速

        # 从模型中读取到的输入输出信息
        self.session: ort.InferenceSession = None
        self.input_names: list[str] = []
        self.onnx_input_width: int = 0
        self.onnx_input_height: int = 0
        self.output_names: list[str] = []

        if not self.check_and_download_model():  # 新模型不ok
            log.error(f'模型 {self.model_name} 未下载成功 请尝试更换代理下载')
            log.info(f'尝试使用备用模型 {self.backup_model_name}')
            self.model_name = self.backup_model_name
            self.model_dir_path = os.path.join(self.model_parent_dir_path, self.model_name)

        self.load_model()

    def check_and_download_model(self) -> bool:
        """
        检查模型是否已经下载好了 如果目录不存在 或者缺少文件 则进行下载
        :return: 返回模型的目录
        """
        if not self.check_model_exists():
            download = self.download_model()
            if not download:
                return False
        return True

    def check_model_exists(self) -> bool:
        """
        检查模型是否已经下载好了，这里只能统一判断onnx是否存在，其它附属文件需要子类自行判断。
        :return:
        """
        onnx_path = os.path.join(self.model_dir_path, 'model.onnx')

        return os.path.exists(self.model_dir_path) and os.path.exists(onnx_path)

    def download_model(self) -> bool:
        """
        下载模型
        :return: 是否成功下载模型
        """
        name = f'{self.model_name}.zip'
        integrity = get_resource_integrity(name)
        downloader = ZipDownloader(CommonDownloaderParam(
            save_file_path=self.model_dir_path, save_file_name=name,
            download_urls={'github': f'{self.model_download_url}/{name}'},
            check_existed_list=[os.path.join(self.model_dir_path, 'model.onnx')],
            expected_sha256=integrity.sha256 if integrity else None,
            expected_size=integrity.size if integrity else None,
            require_integrity=True,
        ))
        return downloader.download(
            proxy_url=self.personal_proxy or None,
            ghproxy_url=self.gh_proxy_url if self.gh_proxy and not self.personal_proxy else None,
        )

    def unzip_model(self, zip_file_path: str) -> None:
        """
        解压文件
        :param zip_file_path: 压缩文件路径
        :return:
        """
        integrity = get_resource_integrity(f'{self.model_name}.zip')
        if integrity is None:
            raise ValueError(f'模型没有可信校验摘要：{self.model_name}')
        archive = Path(zip_file_path)
        with archive.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if archive.stat().st_size != integrity.size or digest != integrity.sha256:
            raise ValueError(f'模型压缩包校验失败：{zip_file_path}')
        log.info('开始解压文件 %s', zip_file_path)

        if not os.path.exists(self.model_dir_path):
            os.mkdir(self.model_dir_path)

        if not file_utils.unzip_file(zip_file_path, self.model_dir_path, required_files=['model.onnx']):
            raise ValueError(f'模型压缩包解压失败：{zip_file_path}')

        log.info('解压完成 %s', zip_file_path)

    def load_model(self) -> None:
        """
        加载模型
        :return:
        """
        availables = ort.get_available_providers()

        if self.gpu:
            if 'CUDAExecutionProvider' in availables:
                providers = ['CUDAExecutionProvider']
            elif 'DmlExecutionProvider' in availables:
                providers = ['DmlExecutionProvider']
            else:
                providers = ['CPUExecutionProvider']
                log.warning('未找到GPU执行提供程序，回退到CPU')
        else:
            providers = ['CPUExecutionProvider']

        onnx_path = os.path.join(self.model_dir_path, 'model.onnx')
        log.info('加载模型 %s', onnx_path)

        session_options = ort.SessionOptions()
        if "DmlExecutionProvider" in providers:
            session_options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            session_options.enable_mem_pattern = False
        # 关闭线程池自旋：ORT 默认线程空闲时忙等不睡，会持续占用 CPU 并拖慢推理
        session_options.add_session_config_entry('session.intra_op.allow_spinning', '0')
        session_options.add_session_config_entry('session.inter_op.allow_spinning', '0')

        log.info('开始创建ONNX Runtime会话 %s providers=%s', onnx_path, providers)
        self.session = gpu_executor.create_onnx_session(
            lambda: ort.InferenceSession(
                onnx_path,
                sess_options=session_options,
                providers=providers,
            ),
            providers=providers,
        )
        log.info('创建ONNX Runtime会话完成 providers=%s', self.session.get_providers())
        self.get_input_details()
        self.get_output_details()

    def run_session(self, output_names: list[str], input_feed: dict):
        return gpu_executor.run_session(self.session, output_names, input_feed=input_feed)

    def get_input_details(self):
        model_inputs = self.session.get_inputs()
        self.input_names = [model_inputs[i].name for i in range(len(model_inputs))]

        shape = model_inputs[0].shape
        self.onnx_input_height = shape[2]
        self.onnx_input_width = shape[3]

    def get_output_details(self):
        model_outputs = self.session.get_outputs()
        self.output_names = [model_outputs[i].name for i in range(len(model_outputs))]
