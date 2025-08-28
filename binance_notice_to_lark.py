import requests
import json
import time
import os
from datetime import datetime

# 配置参数
LARK_WEBHOOK = "https://open.larksuite.com/open-apis/bot/v2/hook/2f94af95-61e7-4498-a156-306f9312883b"
CHECK_INTERVAL = 300  # 检查间隔（秒），5分钟
LAST_ID_FILE = "last_announcement_id.txt"


def get_last_announcement_id():
    """获取上次检查的最新公告ID"""
    try:
        if os.path.exists(LAST_ID_FILE):
            with open(LAST_ID_FILE, "r") as f:
                return int(f.read().strip())
        return 0
    except Exception as e:
        print(f"读取最后公告ID失败: {e}")
        return 0


def save_last_announcement_id(announcement_id):
    """保存最新公告ID"""
    try:
        with open(LAST_ID_FILE, "w") as f:
            f.write(str(announcement_id))
        print(f"已保存最新公告ID: {announcement_id}")
    except Exception as e:
        print(f"保存公告ID失败: {e}")


def get_latest_announcements():
    """获取最新公告列表"""
    url = "https://www.binance.com/bapi/apex/v1/public/apex/cms/article/list/query"
    params = {
        "type": 1,
        "pageNo": 1,
        "pageSize": 50
    }
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36",
        "lang": "zh-CN",
        "accept-language": "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6"
    }

    try:
        response = requests.get(url, params=params, headers=headers)
        response.raise_for_status()
        data = response.json()

        if data.get("code") == "000000" and data.get("data", {}).get("catalogs"):
            articles = data["data"]["catalogs"][0]["articles"]
            print(f"成功获取到 {len(articles)} 条公告")
            return articles
        print("公告列表为空")
        return []
    except Exception as e:
        print(f"获取公告列表失败: {e}")
        return []


def get_announcement_detail(article_id):
    """获取公告详情"""
    url = "https://www.binance.com/bapi/composite/v1/public/cms/article/query-by-id"
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
    }
    payload = {"id": article_id}

    try:
        response = requests.post(url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()

        if data.get("code") == "000000":
            return data["data"]
        return None
    except Exception as e:
        print(f"获取公告详情失败: {e}")
        return None


def format_announcement(announcement, detail):
    """格式化公告信息"""
    # 转换时间戳为可读格式
    release_time = datetime.fromtimestamp(detail["releaseTime"] / 1000).strftime("%Y-%m-%d %H:%M:%S")

    # 生成公告URL
    title_slug = announcement["title"].replace(" ", "-").replace("/", "-").replace("(", "").replace(")", "").replace(
        ":", "").lower()
    url = f"https://www.binance.com/zh-CN/support/announcement/{title_slug}-{announcement['code']}"

    # 清理HTML内容
    content = detail["content"]
    content = content.replace("<br>", "\n").replace("</p>", "\n\n")
    content = "".join([c for c in content if c.isprintable()])  # 移除非打印字符

    return {
        "title": announcement["title"],
        "release_time": release_time,
        "url": url,
        "content": content
    }


def send_lark_notification(announcement_info):
    """发送飞书通知"""
    message = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": "🔔 币安新公告通知"
                },
                "template": "blue"
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f"**标题**: {announcement_info['title']}"
                    }
                },
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f"**发布时间**: {announcement_info['release_time']} (UTC+8)"
                    }
                },
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f"**内容摘要**: {announcement_info['content'][:200]}..."
                    }
                },
                {
                    "tag": "action",
                    "actions": [
                        {
                            "tag": "button",
                            "text": {
                                "tag": "plain_text",
                                "content": "查看完整公告"
                            },
                            "url": announcement_info["url"],
                            "type": "primary"
                        }
                    ]
                }
            ]
        }
    }

    try:
        print("正在发送飞书通知...")
        response = requests.post(LARK_WEBHOOK, json=message)
        response.raise_for_status()

        # 打印飞书响应
        print(f"飞书响应状态码: {response.status_code}")
        print(f"飞书响应内容: {response.text}")

        if response.status_code == 200:
            print("飞书通知发送成功")
            return True
        else:
            print(f"飞书通知发送失败，状态码: {response.status_code}")
            return False
    except Exception as e:
        print(f"发送飞书通知失败: {e}")
        return False


def print_banner():
    """打印程序横幅"""
    print("\n" + "=" * 60)
    print("币安公告监控系统")
    print(f"启动时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"检查间隔: {CHECK_INTERVAL}秒")
    print(f"飞书Webhook: {LARK_WEBHOOK}")
    print("=" * 60 + "\n")


def monitor_announcements():
    """监控公告更新"""
    print_banner()

    last_id = get_last_announcement_id()
    print(f"最后已知公告ID: {last_id}")

    # 如果是第一次运行，推送当前最新公告
    if last_id == 0:
        print("\n首次运行，获取最新公告...")
        announcements = get_latest_announcements()
        if announcements:
            latest_announcement = announcements[0]
            detail = get_announcement_detail(latest_announcement["id"])

            if detail:
                formatted = format_announcement(latest_announcement, detail)

                print("\n" + "-" * 60)
                print("第一条公告信息:")
                print(f"标题: {formatted['title']}")
                print(f"发布时间: {formatted['release_time']}")
                print(f"链接: {formatted['url']}")
                print(f"内容摘要: {formatted['content'][:100]}...")
                print("-" * 60 + "\n")

                print("推送第一条公告至Webhook...")
                send_success = send_lark_notification(formatted)

                if send_success:
                    print("第一条公告已成功发送至飞书")
                else:
                    print("第一条公告发送至飞书失败")

                last_id = latest_announcement["id"]
                save_last_announcement_id(last_id)
            else:
                print("无法获取第一条公告详情")
        else:
            print("首次运行，但未获取到公告列表")

    # 打印监控状态
    print("\n监控状态:")
    print(f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"最后已知ID: {last_id}")
    print("监控程序正在运行，等待新公告...")
    print("按 Ctrl+C 退出程序\n")

    # 初始化检查计数器
    check_count = 0

    while True:
        try:
            # 增加检查计数
            check_count += 1
            current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            print(f"[检查 #{check_count}] {current_time} - 正在检查公告更新...")

            announcements = get_latest_announcements()
            if not announcements:
                print(f"[检查 #{check_count}] 未获取到公告列表")
                time.sleep(CHECK_INTERVAL)
                continue

            # 获取最新公告ID
            latest_id = announcements[0]["id"]

            # 检查是否有新公告
            if latest_id > last_id:
                print(f"[检查 #{check_count}] 发现新公告! ID: {latest_id}")

                # 获取所有新公告（按时间倒序）
                new_announcements = [a for a in announcements if a["id"] > last_id]
                print(f"发现 {len(new_announcements)} 条新公告")

                # 按时间顺序处理（从旧到新）
                for announcement in reversed(new_announcements):
                    # 获取公告详情
                    detail = get_announcement_detail(announcement["id"])

                    if detail:
                        formatted = format_announcement(announcement, detail)

                        # 打印新公告信息
                        print("\n" + "-" * 60)
                        print(f"[新公告] 标题: {formatted['title']}")
                        print(f"[新公告] 发布时间: {formatted['release_time']}")
                        print(f"[新公告] 链接: {formatted['url']}")
                        print(f"[新公告] 内容摘要: {formatted['content'][:100]}...")
                        print("-" * 60 + "\n")

                        # 发送飞书通知
                        send_success = send_lark_notification(formatted)

                        if send_success:
                            print("飞书通知已发送")
                        else:
                            print("飞书通知发送失败")
                    else:
                        print(f"无法获取公告ID {announcement['id']} 的详情")

                    # 短暂延迟避免请求过快
                    time.sleep(1)

                # 更新最后已知ID
                last_id = latest_id
                save_last_announcement_id(last_id)
                print(f"已更新最新公告ID: {last_id}")
            else:
                print(f"[检查 #{check_count}] 无新公告，最新ID: {latest_id}")

            # 打印下次检查时间
            next_check = datetime.now().timestamp() + CHECK_INTERVAL
            next_check_time = datetime.fromtimestamp(next_check).strftime("%Y-%m-%d %H:%M:%S")
            print(f"[检查 #{check_count}] 下次检查时间: {next_check_time}")

            # 等待下一次检查
            time.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:
            print("\n程序被用户中断")
            break
        except Exception as e:
            print(f"[错误] 监控过程中出错: {e}")
            time.sleep(60)  # 出错后等待1分钟再重试
            print("恢复监控...")


if __name__ == "__main__":
    try:
        monitor_announcements()
    except Exception as e:
        print(f"程序发生错误: {e}")
    finally:
        print("\n程序已退出")