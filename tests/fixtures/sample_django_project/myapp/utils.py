"""Utility functions used by views."""


def format_article_title(article):
    """Format an article title for display."""
    return article.title.upper()


def get_user_display_name(user):
    """Get a display name for a user."""
    return user.username
