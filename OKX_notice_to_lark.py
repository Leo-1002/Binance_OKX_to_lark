import requests
import json
import time
import os
from datetime import datetime
from tenacity import retry, stop_after_attempt, wait_fixed
import urllib.parse

# ==================== 配置参数 ====================
LARK_WEBHOOK = "https://open.larksuite.com/open-apis/bot/v2/hook/2f94af95-61e7-4498-a156-306f9312883b"  # 飞书机器人Webhook（必填）
CHECK_INTERVAL = 30  # 检查间隔（秒），建议≥5秒（OKX公共接口限速5次/2秒）
LAST_TIMESTAMP_FILE = "last_okx_announcement_timestamp.txt"  # 记录最后时间戳的文件
TARGET_ANN_TYPE = "announcements-delistings"  # 目标公告类型（币对下线，需与公告类型接口返回一致）
MAX_PAGES = 3  # 最大获取页数（根据需求调整，避免过多请求）
TIMEOUT = 20  # 请求超时时间（秒）
RETRY_TIMES = 3  # 失败重试次数
RETRY_DELAY = 2  # 重试间隔（秒）


# ==================================================

def get_last_timestamp():
    """获取上次检查的最新公告时间戳"""
    try:
        if os.path.exists(LAST_TIMESTAMP_FILE):
            with open(LAST_TIMESTAMP_FILE, "r") as f:
                return int(f.read().strip())
        return 0  # 首次运行返回0
    except Exception as e:
        print(f"⚠️ 读取最后公告时间戳失败: {str(e)}")
        return 0


def save_last_timestamp(timestamp):
    """保存最新公告时间戳"""
    try:
        with open(LAST_TIMESTAMP_FILE, "w") as f:
            f.write(str(timestamp))
        print(f"✅ 已保存最新公告时间戳: {timestamp}")
    except Exception as e:
        print(f"⚠️ 保存公告时间戳失败: {str(e)}")


@retry(stop=stop_after_attempt(RETRY_TIMES), wait=wait_fixed(RETRY_DELAY))
def fetch_okx_announcements(page=1):
    """获取OKX公告列表（带分页、重试和调试日志）"""
    base_url = "https://www.okx.com/api/v5/support/announcements"
    headers = {
        "Accept-Language": "zh-CN",  # 指定中文响应
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
        # 模拟浏览器UA
    }
    params = {
        "annType": TARGET_ANN_TYPE,  # 目标公告类型
        "page": str(page),  # 分页参数（从1开始）
        "size": "20"  # 每页数量（最大20）
    }

    try:
        # 打印完整请求URL（调试用）
        full_url = f"{base_url}?{urllib.parse.urlencode(params)}"
        print(f"🔍 正在请求URL: {full_url}")

        # 发送请求（带超时和重试）
        response = requests.get(full_url, headers=headers, timeout=TIMEOUT)
        print(f"📊 响应状态码: {response.status_code}")  # 打印状态码（200表示成功）

        # 检查HTTP错误（如404、500等）
        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as http_err:
            print(f"❌ HTTP错误: {http_err}")
            print(f"❌ 响应内容: {response.text[:500]}...")  # 打印部分响应内容（调试用）
            return None

        # 解析JSON响应
        data = response.json()
        print(f"📄 响应JSON（前500字符）: {json.dumps(data, indent=2)[:500]}...")  # 打印部分JSON（调试用）

        # 校验OKX接口业务状态码（code=0表示成功）
        if data.get("code") != "0":
            print(f"⚠️ OKX接口返回错误: code={data['code']}, msg={data['msg']}")
            return None

        # 提取公告列表（关键：OKX接口返回结构为 {"data": [{"details": [...]}]}）
        # data["data"] 是分页元数据数组，每个元素对应一页公告，details字段存储实际公告列表
        if not data.get("data") or len(data["data"]) < page:
            print(f"⚠️ 第 {page} 页无数据（可能已到最后一页）")
            return []

        page_data = data["data"][page - 1].get("details", [])
        print(f"📄 第 {page} 页获取到 {len(page_data)} 条公告")
        return page_data

    except requests.exceptions.Timeout:
        print(f"❌ 请求超时（已重试 {retry.retry_state.attempt_number}/{RETRY_TIMES} 次）")
        raise  # 触发重试
    except Exception as e:
        print(f"❌ 网络请求失败: {str(e)}")
        raise  # 触发重试


def get_all_announcements():
    """获取所有分页的公告（自动翻页）"""
    all_announcements = []
    for page in range(1, MAX_PAGES + 1):
        print(f"正在获取第 {page} 页公告...")
        page_data = fetch_okx_announcements(page)
        if not page_data:
            break  # 无数据或请求失败时停止翻页
        all_announcements.extend(page_data)
        # 如果当前页数据不足20条，提前终止（无更多数据）
        if len(page_data) < 20:
            break
    return all_announcements


def format_announcement(announcement):
    """格式化公告信息（符合飞书卡片规范）"""
    # 提取时间戳（关键：根据OKX实际返回字段调整，可能为pTime或publishTime）
    # 通过打印响应JSON确认字段名，此处假设为pTime（毫秒级）
    publish_ts = int(announcement.get("pTime", 0)) / 1000  # 转换为秒级时间戳
    publish_date = datetime.fromtimestamp(publish_ts).strftime("%Y-%m-%d %H:%M:%S (UTC+8)")

    # 提取公告链接（OKX公告链接格式通常为：https://www.okx.com/help/公告ID）
    # 通过打印响应JSON确认链接字段名，此处假设为id
    link = f"https://www.okx.com/help/{announcement.get('id', '')}" if announcement.get("id") else "链接暂不可用"

    return {
        "title": announcement.get("title", "无标题"),  # 公告标题
        "publish_date": publish_date,  # 发布时间
        "link": link,  # 公告链接
        "raw_data": announcement  # 保留原始数据用于调试
    }


def send_lark_notification(announcement):
    """发送飞书交互式卡片通知"""
    # 构造飞书卡片消息（符合飞书开放平台规范）
    card_content = {
        "msg_type": "interactive",
        "card": {
            "config": {
                "wide_screen_mode": True,  # 宽屏模式
                "enable_forward": True  # 允许转发
            },
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": "🔔 OKX重要公告通知"
                },
                "template": "blue",  # 蓝色模板
                "desc": {
                    "tag": "plain_text",
                    "content": "您关注的币对下线公告有更新"
                }
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f" **标题**\n{announcement['title']}"  # 标题（Markdown格式）
                    }
                },
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f" **发布时间**\n{announcement['publish_date']}"  # 发布时间
                    }
                },
            ]
        }
    }

    try:
        # 发送请求到飞书机器人Webhook
        response = requests.post(LARK_WEBHOOK, json=card_content, timeout=TIMEOUT)
        response.raise_for_status()  # 检查HTTP错误

        # 解析飞书响应（code=0表示成功）
        res_data = response.json()
        if res_data.get("code") == 0:
            print("✅ 飞书通知发送成功")
            return True
        else:
            print(f"❌ 飞书通知发送失败: code={res_data['code']}, msg={res_data['msg']}")
            return False
    except Exception as e:
        print(f"❌ 发送飞书通知时发生异常: {str(e)}")
        return False


def initial_setup():
    """首次运行初始化（获取并推送最新公告）"""
    print("=" * 60)
    print("OKX公告监控系统（币对下线专用）")
    print(f"飞书Webhook: {LARK_WEBHOOK}")
    print(f"监控类型: {TARGET_ANN_TYPE}")
    print(f"检查间隔: {CHECK_INTERVAL}秒")
    print("=" * 60 + "\n")

    # 首次运行时获取并推送最新公告
    print("🔍 正在获取初始公告数据...")
    all_announcements = get_all_announcements()

    if not all_announcements:
        print("⚠️ 首次运行未获取到任何公告，将等待后续更新...")
        return 0

    # 按发布时间倒序排序（确保最新的在最前面）
    sorted_announcements = sorted(all_announcements, key=lambda x: int(x.get("pTime", 0)), reverse=True)
    latest_announcement = sorted_announcements[0]

    # 格式化并推送第一条公告
    formatted_ann = format_announcement(latest_announcement)
    print("\n📢 首次检测到最新公告:")
    print(f"标题: {formatted_ann['title']}")
    print(f"时间: {formatted_ann['publish_date']}")
    print(f"链接: {formatted_ann['link']}\n")

    # 发送飞书通知
    send_success = send_lark_notification(formatted_ann)
    if send_success:
        # 保存最新时间戳（使用pTime字段）
        save_last_timestamp(int(latest_announcement.get("pTime", 0)))
        return int(latest_announcement.get("pTime", 0))

    return 0


def monitor_loop(last_ts):
    """监控主循环（持续检测新公告）"""
    check_count = 0
    while True:
        try:
            check_count += 1
            current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"\n🔍 [检查 #{check_count}] {current_time} - 开始检测公告更新...")

            # 获取所有公告
            all_announcements = get_all_announcements()
            if not all_announcements:
                print("ℹ️ 本次检查未获取到新公告")
                time.sleep(CHECK_INTERVAL)
                continue

            # 按时间倒序排序
            sorted_announcements = sorted(all_announcements, key=lambda x: int(x.get("pTime", 0)), reverse=True)
            latest_ts = int(sorted_announcements[0].get("pTime", 0))

            # 检测是否有新公告（当前最新时间戳 > 上次记录的时间戳）
            if latest_ts > last_ts:
                print(f"🎉 发现新公告！最新时间戳: {latest_ts}（上次记录: {last_ts}）")

                # 筛选所有新公告（时间戳大于上次记录）
                new_announcements = [
                    a for a in sorted_announcements
                    if int(a.get("pTime", 0)) > last_ts
                ]

                # 按时间顺序推送（从旧到新，避免刷屏）
                for ann in reversed(new_announcements):
                    formatted = format_announcement(ann)
                    print("\n📢 新公告详情:")
                    print(f"标题: {formatted['title']}")
                    print(f"时间: {formatted['publish_date']}")
                    print(f"链接: {formatted['link']}")

                    # 发送飞书通知
                    send_lark_notification(formatted)
                    time.sleep(1)  # 短暂延迟避免请求过快

                # 更新最后时间戳
                save_last_timestamp(latest_ts)
                print(f"✅ 已更新最后检测时间戳为: {latest_ts}")
            else:
                print(f"ℹ️ 无新公告，当前最新时间戳: {latest_ts}")

            # 计算下次检查时间
            next_check = datetime.now().timestamp() + CHECK_INTERVAL
            next_check_str = datetime.fromtimestamp(next_check).strftime("%Y-%m-%d %H:%M:%S")
            print(f"⏳ 下次检查时间: {next_check_str}")

            # 等待下一次检查
            time.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:
            print("\n👋 用户手动终止程序")
            break
        except Exception as e:
            print(f"❌ 监控过程中发生异常: {str(e)}")
            time.sleep(60)  # 异常后等待1分钟重试
            print("♻️ 已恢复监控...")


if __name__ == "__main__":
    # 首次初始化（获取初始时间戳）
    last_timestamp = initial_setup()

    # 启动监控循环（仅当首次初始化成功时）
    if last_timestamp > 0:
        print("\n🚀 监控程序启动完成，开始持续监控...")
        monitor_loop(last_timestamp)
    else:
        print("\n❌ 首次初始化失败，程序退出")