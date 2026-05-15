import requests
import sys
import time

# ==========================================
# Configuration
# ==========================================
TOKEN = "OGI5NmM4ODMtYThkNy00YzgzLTg4YzQtNDQ0ODA2ZWNkYTUyYTcxNWYyOGQtNjU5_PF84_bdeda060-c2fe-4808-bd9c-c516034e92fb"

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json"
}
BASE_URL = "https://webexapis.com/v1"

# ==========================================
# Helper Functions
# ==========================================
def api_get(endpoint, params=None):
    url = f"{BASE_URL}{endpoint}"
    response = requests.get(url, headers=HEADERS, params=params)
    response.raise_for_status()
    return response.json()

def api_put(endpoint, payload):
    url = f"{BASE_URL}{endpoint}"
    response = requests.put(url, headers=HEADERS, json=payload)
    response.raise_for_status()
    return response.json() if response.text else {}

# ==========================================
# Main Flow
# ==========================================
def main():
    print("--- Webex Calling Number Assignment Automation ---\n")

    user_data = {}

    try:
        # ---------------------------------------------------------
        # Step 0: Pre-fetch all static org data before prompting
        # ---------------------------------------------------------
        print("Prefetching organization data (locations, licenses, groups)...")

        locations_res = api_get("/locations")
        locations = locations_res.get("items", [])
        if not locations:
            print("Error: No locations found for this organization.")
            sys.exit(1)

        calling_license_id = None
        for lic in api_get("/licenses").get("items", []):
            if "Calling" in lic["name"] and "Professional" in lic["name"]:
                calling_license_id = lic["id"]
                user_data['license_name'] = lic["name"]
                break
        if not calling_license_id:
            print("Error: Could not find a Webex Calling - Professional license.")
            sys.exit(1)
        user_data['calling_license_id'] = calling_license_id

        target_group_id = None
        for group in api_get("/groups").get("items", []):
            if group["displayName"].lower() == "webex calling users":
                target_group_id = group["id"]
                break
        if not target_group_id:
            print("Error: Could not find a group named 'Webex Calling Users'.")
            sys.exit(1)
        user_data['group_id'] = target_group_id

        print(f"   License:   {user_data['license_name']}")
        print(f"   Group:     Webex Calling Users")
        print(f"   Locations: {len(locations)} found\n")

        # ---------------------------------------------------------
        # Step 1: Fetch the target user (cache full record for licenses)
        # ---------------------------------------------------------
        email = input("1. Enter the email address of the user to assign: ").strip()
        print(f"   Fetching user: {email}...")

        people_res = api_get("/people", params={"email": email})
        if not people_res.get("items"):
            print("Error: User not found.")
            sys.exit(1)

        person = people_res["items"][0]
        user_data['person_id'] = person["id"]
        user_data['display_name'] = person["displayName"]
        user_data['email'] = email
        user_data['existing_licenses'] = person.get("licenses", [])
        print(f"   Found: {user_data['display_name']} ({user_data['person_id']})\n")

        # ---------------------------------------------------------
        # Step 2: Select location from pre-fetched list
        # ---------------------------------------------------------
        print("2. Available locations:")
        for i, loc in enumerate(locations):
            print(f"   [{i + 1}] {loc['name']} (ID: {loc['id'][:10]}...)")

        loc_choice = int(input("   Select location number: ")) - 1
        selected_location = locations[loc_choice]
        user_data['location_id'] = selected_location["id"]
        user_data['location_name'] = selected_location["name"]
        print(f"   Selected: {user_data['location_name']}\n")

        # ---------------------------------------------------------
        # Step 3: Fetch unassigned numbers for selected location
        # ---------------------------------------------------------
        print(f"3. Fetching unassigned numbers for {user_data['location_name']}...")
        numbers = api_get(
            "/telephony/config/numbers",
            params={"locationId": user_data['location_id'], "state": "UNASSIGNED"}
        ).get("items", [])

        if not numbers:
            print("Error: No unassigned numbers available for this location.")
            sys.exit(1)

        for i, num in enumerate(numbers):
            print(f"   [{i + 1}] {num.get('phoneNumber', num.get('extension', 'Unknown'))}")

        num_choice = int(input("   Select number to assign: ")) - 1
        selected_number = numbers[num_choice]
        user_data['assigned_number'] = selected_number.get('phoneNumber')
        user_data['assigned_extension'] = selected_number.get('extension')
        display_num = user_data['assigned_number'] or user_data['assigned_extension']
        print(f"   Selected: {display_num}\n")

        # ---------------------------------------------------------
        # Step 4: Confirm before executing
        # ---------------------------------------------------------
        print("==========================================")
        print("4. VERIFY ASSIGNMENT INFORMATION")
        print("==========================================")
        print(f"User:         {user_data['display_name']} ({user_data['email']})")
        print(f"Location:     {user_data['location_name']}")
        print(f"License:      {user_data['license_name']}")
        print(f"Phone Number: {display_num}")
        print(f"Group:        Webex Calling Users")
        print("==========================================")

        while True:
            confirm = input("Proceed? Type 'y' to execute or 'n' to cancel: ").strip().lower()
            if confirm == 'y':
                break
            elif confirm == 'n':
                print("Operation cancelled by user.")
                sys.exit(0)
            else:
                print("   Invalid input — please type 'y' or 'n'.")

        # ---------------------------------------------------------
        # Build all payloads before touching the API
        # ---------------------------------------------------------
        merged_licenses = list(user_data['existing_licenses'])
        if user_data['calling_license_id'] not in merged_licenses:
            merged_licenses.append(user_data['calling_license_id'])

        person_payload = {
            "locationId": user_data['location_id'],
            "licenses": merged_licenses
        }

        telephony_payload = {}
        if user_data.get('assigned_number'):
            telephony_payload["phoneNumbers"] = [{"primary": True, "phoneNumber": user_data['assigned_number']}]
        if user_data.get('assigned_extension'):
            telephony_payload["extension"] = user_data['assigned_extension']

        group_payload = {
            "members": [{"id": user_data['person_id'], "type": "PEOPLE"}]
        }

        # ---------------------------------------------------------
        # Execute all changes
        # ---------------------------------------------------------
        print("\nApplying changes...")

        print("-> Updating user location and licenses...")
        api_put(f"/people/{user_data['person_id']}", person_payload)

        print("-> Assigning phone number (handling provisioning delay)...")
        max_retries = 5
        retry_delay = 5
        for attempt in range(1, max_retries + 1):
            try:
                api_put(f"/telephony/config/people/{user_data['person_id']}", telephony_payload)
                break
            except requests.exceptions.HTTPError:
                if attempt < max_retries:
                    print(f"   [Attempt {attempt}/{max_retries}] Not provisioned yet — retrying in {retry_delay}s...")
                    time.sleep(retry_delay)
                else:
                    print(f"   [Attempt {attempt}/{max_retries}] Failed after all retries.")
                    raise

        print("-> Adding user to 'Webex Calling Users' group...")
        api_put(f"/groups/{user_data['group_id']}/members", group_payload)

        # ---------------------------------------------------------
        # Verify all changes by re-fetching and comparing
        # ---------------------------------------------------------
        print("\nVerifying changes...")
        failures = []

        verified_person = api_get(f"/people/{user_data['person_id']}")
        if verified_person.get("locationId") != user_data['location_id']:
            failures.append(f"Location mismatch: expected '{user_data['location_name']}', got '{verified_person.get('locationId')}'")
        if user_data['calling_license_id'] not in verified_person.get("licenses", []):
            failures.append(f"License not present: {user_data['license_name']}")

        verified_telephony = api_get(f"/telephony/config/people/{user_data['person_id']}")
        if user_data.get('assigned_number'):
            live_numbers = [n.get("phoneNumber") for n in verified_telephony.get("phoneNumbers", [])]
            if user_data['assigned_number'] not in live_numbers:
                failures.append(f"Phone number not assigned: {user_data['assigned_number']}")
        if user_data.get('assigned_extension'):
            if verified_telephony.get("extension") != user_data['assigned_extension']:
                failures.append(f"Extension not assigned: {user_data['assigned_extension']}")

        verified_group = api_get(f"/groups/{user_data['group_id']}/members")
        member_ids = [m.get("id") for m in verified_group.get("members", [])]
        if user_data['person_id'] not in member_ids:
            failures.append("User not found in 'Webex Calling Users' group.")

        if failures:
            print("\nWarning: One or more changes could not be verified:")
            for f in failures:
                print(f"   - {f}")
        else:
            print("All changes verified successfully.")

    except requests.exceptions.HTTPError as e:
        print(f"\nAPI Error: {e.response.status_code} - {e.response.text}")
    except Exception as e:
        print(f"\nUnexpected error: {e}")

if __name__ == "__main__":
    main()
