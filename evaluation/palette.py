"""Node colours and labels shared by the report charts (plotstyle) and the dashboard.

Colour follows the node, in fixed slot order (validated with the dataviz palette
checker: all hard checks pass; aqua/yellow/magenta are below 3:1 on the light
surface, so charts carry direct labels or a table view as well).
"""

NODE_COLOR = {
    "edge1": "#2a78d6",      # slot 1 blue    - the phone
    "mumbai": "#eb6834",     # slot 2 orange
    "us_east_1": "#1baf7a",  # slot 3 aqua
    "stockholm": "#eda100",  # slot 4 yellow
    "edge2": "#e87ba4",      # slot 5 magenta
}
NODE_LABEL = {"edge1": "Phone (edge1)", "edge2": "Edge 2", "mumbai": "Mumbai",
              "us_east_1": "us-east-1", "stockholm": "Stockholm"}
NODE_ORDER = ["edge1", "edge2", "mumbai", "us_east_1", "stockholm"]
