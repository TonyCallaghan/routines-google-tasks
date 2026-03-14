import json
import os
import sys

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/tasks"]
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(BASE_DIR, "credentials.json")
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")
TASKS_FILE = os.path.join(BASE_DIR, "tasks.json")


def load_credentials():
    creds = None

    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds:
        flow = InstalledAppFlow.from_client_secrets_file(
            CREDENTIALS_FILE,
            SCOPES
        )
        creds = flow.run_local_server(port=8080, open_browser=False)

        with open(TOKEN_FILE, "w", encoding="utf-8") as token:
            token.write(creds.to_json())

    return creds


def load_config():
    if not os.path.exists(TASKS_FILE):
        print(f"Missing config file: {TASKS_FILE}")
        sys.exit(1)

    with open(TASKS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def get_tasklist_by_name(service, target_name):
    results = service.tasklists().list().execute()
    tasklists = results.get("items", [])

    for tasklist in tasklists:
        if tasklist["title"] == target_name:
            return tasklist

    return None


def list_tasks(service, tasklist_id, show_completed=True, show_hidden=True, show_deleted=False):
    results = service.tasks().list(
        tasklist=tasklist_id,
        showCompleted=show_completed,
        showHidden=show_hidden,
        showDeleted=show_deleted
    ).execute()
    return results.get("items", [])


def find_visible_top_level_task_by_title(service, tasklist_id, title):
    tasks = list_tasks(
        service,
        tasklist_id,
        show_completed=True,
        show_hidden=False,
        show_deleted=False
    )

    for task in tasks:
        if "parent" not in task and task.get("title") == title:
            return task

    return None


def get_last_visible_top_level_task_id(service, tasklist_id):
    tasks = list_tasks(
        service,
        tasklist_id,
        show_completed=True,
        show_hidden=False,
        show_deleted=False
    )

    top_level = [t for t in tasks if "parent" not in t]

    if not top_level:
        return None

    return top_level[-1]["id"]


def insert_top_level_task(service, tasklist_id, title, previous_task_id=None):
    body = {"title": title}
    kwargs = {
        "tasklist": tasklist_id,
        "body": body
    }

    if previous_task_id:
        kwargs["previous"] = previous_task_id

    return service.tasks().insert(**kwargs).execute()


def insert_subtask(service, tasklist_id, parent_task_id, title, previous_task_id=None):
    body = {"title": title}
    kwargs = {
        "tasklist": tasklist_id,
        "body": body,
        "parent": parent_task_id
    }

    if previous_task_id:
        kwargs["previous"] = previous_task_id

    return service.tasks().insert(**kwargs).execute()


def ensure_anchor_exists(service, tasklist_id, anchor_title):
    anchor = find_visible_top_level_task_by_title(service, tasklist_id, anchor_title)
    if anchor:
        return anchor

    print(f"Visible anchor not found. Creating a new one: {anchor_title}")
    last_top_level_id = get_last_visible_top_level_task_id(service, tasklist_id)
    return insert_top_level_task(service, tasklist_id, anchor_title, previous_task_id=last_top_level_id)


def main():
    config = load_config()

    tasklist_name = config.get("tasklist_name", "My Tasks")
    anchor_title = config.get("anchor_title")
    tasks_to_create = config.get("tasks", [])

    if not anchor_title:
        print("Missing 'anchor_title' in tasks.json")
        sys.exit(1)

    creds = load_credentials()
    service = build("tasks", "v1", credentials=creds)

    tasklist = get_tasklist_by_name(service, tasklist_name)
    if not tasklist:
        print(f"Task list not found: {tasklist_name}")
        sys.exit(1)

    tasklist_id = tasklist["id"]

    anchor_task = ensure_anchor_exists(service, tasklist_id, anchor_title)
    previous_top_level_id = anchor_task["id"]

    created_count = 0

    for item in tasks_to_create:
        if isinstance(item, str):
            created_task = insert_top_level_task(
                service,
                tasklist_id,
                item,
                previous_task_id=previous_top_level_id
            )
            previous_top_level_id = created_task["id"]
            created_count += 1
            print(f"Added task: {created_task['title']}")
            continue

        if isinstance(item, dict):
            title = item.get("title")
            subtasks = item.get("subtasks", [])

            if not title:
                continue

            parent_task = insert_top_level_task(
                service,
                tasklist_id,
                title,
                previous_task_id=previous_top_level_id
            )
            previous_top_level_id = parent_task["id"]
            created_count += 1
            print(f"Added parent task: {parent_task['title']}")

            previous_subtask_id = None
            for subtask_title in subtasks:
                subtask = insert_subtask(
                    service,
                    tasklist_id,
                    parent_task["id"],
                    subtask_title,
                    previous_task_id=previous_subtask_id
                )
                previous_subtask_id = subtask["id"]
                created_count += 1
                print(f"  Added subtask: {subtask['title']}")

    print(f"\nDone. Created {created_count} task(s) in '{tasklist_name}' under '{anchor_title}'.")


if __name__ == "__main__":
    main()