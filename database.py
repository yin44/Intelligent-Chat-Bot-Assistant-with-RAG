import sqlite3
import json
from datetime import datetime
from typing import List, Dict, Optional

class ChatDatabase:
    def __init__(self, db_path: str = "chat_history.db"):
        self.db_path = db_path
        self.init_database()
    
    def init_database(self):
        """Initialize the database with conversations and messages tables"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Create conversations table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    model_used TEXT DEFAULT 'llama-3.1-8b-instant'
                )
            ''')
            
            # Create messages table
            cursor.execute('''
                DROP TABLE IF EXISTS messages;
            ''') # Drop table to easily add new column in development

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    model_used TEXT,
                    file_name TEXT, -- New column for file name
                    FOREIGN KEY (conversation_id) REFERENCES conversations (id) ON DELETE CASCADE
                )
            ''')
            
            conn.commit();
    
    def create_conversation(self, title: str = "New Chat", model_used: str = "llama-3.1-8b-instant") -> int:
        """Create a new conversation and return its ID"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor();
            cursor.execute(
                "INSERT INTO conversations (title, model_used) VALUES (?, ?)",
                (title, model_used)
            );
            return cursor.lastrowid;
    
    def add_message(self, conversation_id: int, role: str, content: str, model_used: str = None, file_name: str = None):
        """Add a message to a conversation, optionally with a file name"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor();
            cursor.execute(
                """INSERT INTO messages (conversation_id, role, content, model_used, file_name) 
                   VALUES (?, ?, ?, ?, ?)""",
                (conversation_id, role, content, model_used, file_name)
            );
            # Update conversation timestamp
            cursor.execute(
                "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (conversation_id,)
            );
            conn.commit();
    
    def get_conversation(self, conversation_id: int) -> Optional[Dict]:
        """Get a conversation with all its messages"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor();
            
            # Get conversation details
            cursor.execute(
                "SELECT id, title, created_at, updated_at, model_used FROM conversations WHERE id = ?",
                (conversation_id,)
            );
            conversation = cursor.fetchone();
            
            if not conversation:
                return None;
            
            # Get all messages for this conversation
            cursor.execute(
                "SELECT id, role, content, timestamp, model_used, file_name FROM messages WHERE conversation_id = ? ORDER BY timestamp",
                (conversation_id,)
            );
            messages = cursor.fetchall();
            
            return {
                "id": conversation[0],
                "title": conversation[1],
                "created_at": conversation[2],
                "updated_at": conversation[3],
                "model_used": conversation[4],
                "messages": [
                    {
                        "id": msg[0],
                        "role": msg[1],
                        "content": msg[2],
                        "timestamp": msg[3],
                        "model_used": msg[4],
                        "file_name": msg[5] # Include file_name
                    }
                    for msg in messages
                ]
            };
    
    def get_all_conversations(self) -> List[Dict]:
        """Get all conversations (without messages) ordered by most recent"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor();
            cursor.execute(
                """SELECT id, title, created_at, updated_at, model_used 
                   FROM conversations 
                   ORDER BY updated_at DESC"""
            );
            conversations = cursor.fetchall();
            
            return [
                {
                    "id": conv[0],
                    "title": conv[1],
                    "created_at": conv[2],
                    "updated_at": conv[3],
                    "model_used": conv[4]
                }
                for conv in conversations
            ];
    
    def get_conversation_title(self, conversation_id: int) -> str:
        """Get the title of a specific conversation."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor();
            cursor.execute("SELECT title FROM conversations WHERE id = ?", (conversation_id,));
            result = cursor.fetchone();
            return result[0] if result else "New Chat";

    def update_conversation_title(self, conversation_id: int, new_title: str):
        """Update the title of a specific conversation."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor();
            cursor.execute("UPDATE conversations SET title = ? WHERE id = ?", (new_title, conversation_id));
            conn.commit();

    def delete_conversation(self, conversation_id: int):
        """Delete a conversation and all its messages."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor();
            # First, delete all messages associated with the conversation
            cursor.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,));
            # Then, delete the conversation itself
            cursor.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,));
            conn.commit();
    
    def get_conversation_messages(self, conversation_id: int) -> List[Dict]:
        """Get only the messages for a specific conversation"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor();
            cursor.execute(
                "SELECT role, content, file_name FROM messages WHERE conversation_id = ? ORDER BY timestamp",
                (conversation_id,)
            );
            messages = cursor.fetchall();
            
            return [
                {"role": msg[0], "content": msg[1], "file_name": msg[2]} # Include file_name
                for msg in messages
            ];