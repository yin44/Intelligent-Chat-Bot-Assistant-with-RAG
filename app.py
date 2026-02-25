
import os
import uuid
from flask import Flask, render_template, request, jsonify, session
from werkzeug.utils import secure_filename
import os
import uuid
import chromadb
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma
from langchain_classic.chains.retrieval_qa.base import RetrievalQA
from langchain_groq import ChatGroq
from groq import Groq
from dotenv import load_dotenv
from database import ChatDatabase

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", str(uuid.uuid4()))

# Initialize database
db = ChatDatabase()

# Initialize Groq client
api_key = os.environ.get("GROQ_API_KEY")
client = Groq(api_key=api_key)

# RAG Configuration
UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Initialize vector store
embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
vectorstore = Chroma(persist_directory="./chroma_db", embedding_function=embeddings)

# Initialize LLM for RAG
llm = ChatGroq(groq_api_key=api_key, model_name="llama-3.1-8b-instant")

@app.route("/")
def index():
    # The frontend will now handle conversation creation and state
    return render_template("index.html")

@app.route("/chat", methods=["POST"])
def chat():
    user_message = request.json.get("message")
    selected_model = request.json.get("model", "llama-3.1-8b-instant")
    # Get conversation_id from the frontend request body
    conversation_id = request.json.get("conversation_id")

    if not conversation_id:
        return jsonify({"error": "No conversation ID provided."}), 400

    if not client.api_key:
        return jsonify({"error": "Groq API key is not configured."}), 500

    # 1. Add user message to the database
    db.add_message(conversation_id, "user", user_message, selected_model)

    # 2. Load the conversation history
    conversation_history = db.get_conversation_messages(conversation_id)

    # Filter out the 'file_name' property before sending to Groq API
    groq_messages = [{"role": msg["role"], "content": msg["content"]} for msg in conversation_history]

    try:
        # 3. Call Groq API with the filtered history
        chat_completion = client.chat.completions.create(
            messages=groq_messages,
            model=selected_model,
        )
        bot_message = chat_completion.choices[0].message.content

        # 4. Add bot's response to the database
        db.add_message(conversation_id, "assistant", bot_message, selected_model)

        return jsonify({"response": bot_message})
    except Exception as e:
        error_message = f"An error occurred with Groq API in /chat: {str(e)}"
        print(error_message)
        return jsonify({"error": "An error occurred while communicating with the Groq API."}), 500

@app.route("/conversations", methods=["GET"])
def get_conversations():
    conversations = db.get_all_conversations()
    return jsonify(conversations)

@app.route("/conversations", methods=["POST"])
def create_conversation():
    # Create a new conversation and just return its ID and default title
    new_id = db.create_conversation()
    return jsonify({"id": new_id, "title": "New Chat"})

@app.route("/conversations/<int:conversation_id>", methods=["GET", "DELETE"])
def manage_conversation(conversation_id):
    if request.method == "DELETE":
        db.delete_conversation(conversation_id)
        return jsonify({"success": True, "message": "Conversation deleted."})

    # GET request logic
    conversation = db.get_conversation(conversation_id)
    if conversation:
        return jsonify(conversation)
    return jsonify({"error": "Conversation not found"}), 404

@app.route("/conversations/<int:conversation_id>/generate-title", methods=["POST"])
def generate_title(conversation_id):
    """Generate and update a title for a conversation based on its content."""
    history = db.get_conversation_messages(conversation_id)
    
    if not history or len(history) < 2:
        # Not enough content to generate a title
        return jsonify({"error": "Not enough content to generate a title."}), 400

    # Create a prompt for the AI to generate a title
    prompt_content = "Summarize the following conversation into a short, descriptive title of 5 words or less. Do not use quotation marks. The conversation is:\n\n"
    for msg in history:
        prompt_content += f"{msg['role']}: {msg['content']}\n"
    
    try:
        title_completion = client.chat.completions.create(
            messages=[{"role": "user", "content": prompt_content}],
            model="llama-3.1-8b-instant", # Use a fast model for this
        )
        new_title = title_completion.choices[0].message.content.strip().replace('"', '')

        # Update the database with the new title
        db.update_conversation_title(conversation_id, new_title)

        return jsonify({"title": new_title})
    except Exception as e:
        print(f"Error generating title with Groq API: {e}")
        return jsonify({"error": "Failed to generate title."}), 500

def process_document(file_path: str):
    """Processes an uploaded document, clears existing documents, and adds the new ones to the vector store."""
    try:
        if file_path.endswith(".pdf"):
            loader = PyPDFLoader(file_path)
        elif file_path.endswith(".txt"):
            loader = TextLoader(file_path)
        else:
            return False, "Unsupported file type."

        documents = loader.load()

        # Split documents
        text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
        splits = text_splitter.split_documents(documents)

        # Clear existing documents from the vector store and add the new ones
        # Get the collection name (assuming it's the default)
        collection_name = vectorstore._collection.name if hasattr(vectorstore, '_collection') else None
        
        if collection_name:
            # Delete all existing documents in the collection
            vectorstore._collection.delete(where={"id": {"$ne": ""}})  # Delete all documents where id is not empty
        
        # Add the new documents
        vectorstore.add_documents(splits)
        
        return True, f"Processed {len(splits)} document chunks."
    except Exception as e:
        return False, str(e)

@app.route("/rag-chat", methods=["POST"])
def rag_chat():
    """
    Handles chat with RAG functionality.
    Accepts multipart/form-data with a 'document' file and form fields for 'message' and 'conversation_id'.
    """
    conversation_id = request.form.get("conversation_id", type=int)
    user_message = request.form.get("message")
    
    if not user_message or not conversation_id:
        return jsonify({"error": "Message or conversation ID is missing."}), 400

    # Check if a new document is being uploaded with this message
    if 'document' in request.files:
        file = request.files['document']
        if file and file.filename != '':
            filename = secure_filename(file.filename)
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            try:
                file.save(file_path)
                # Process the new document, which now clears the old one
                process_document(file_path)
            except Exception as e:
                return jsonify({"error": f"File handling failed: {str(e)}"}), 500

    try:
        # Check if the conversation needs a title
        conversation = db.get_conversation(conversation_id)
        if conversation and conversation['title'] == 'New Chat':
            # Generate title based on the first user message
            prompt_content = f"Summarize the following query into a short, descriptive title of 5 words or less. Do not use quotation marks. Query: {user_message}"
            title_completion = client.chat.completions.create(
                messages=[{"role": "user", "content": prompt_content}],
                model="llama-3.1-8b-instant",
            )
            new_title = title_completion.choices[0].message.content.strip().replace('"', '')
            db.update_conversation_title(conversation_id, new_title)

        # Get RAG response
        rag_response = get_rag_response(user_message)
        
        # Store user message and bot response
        db.add_message(conversation_id, "user", user_message, file_name=file.filename if 'document' in request.files else None)
        db.add_message(conversation_id, "assistant", rag_response)
        
        return jsonify({"response": rag_response, "title": new_title if 'new_title' in locals() else None})
    except Exception as e:
        print(f"Error in RAG chat with Groq API: {e}")
        return jsonify({"error": f"RAG processing failed: {str(e)}"}), 500

@app.route("/check-rag", methods=["GET"])
def check_rag_status():
    """Check if RAG is available."""
    try:
        # Check if vector store has any documents
        results = vectorstore.similarity_search("test", k=1)
        has_documents = len(results) > 0
        return jsonify({"has_documents": has_documents, "document_count": len(results)})
    except Exception as e:
        return jsonify({"has_documents": False, "error": str(e)})

def get_rag_response(query: str, conversation_history: list = None):
    """Retrieves relevant documents and generates a RAG-based response."""
    try:
        retriever = vectorstore.as_retriever()
        qa_chain = RetrievalQA.from_chain_type(
            llm=llm,
            chain_type="stuff",
            retriever=retriever,
            return_source_documents=True
        )
        
        # If conversation history is provided, we might want to incorporate it
        # For simplicity, we'll just use the latest query for retrieval for now.
        # More advanced RAG would involve a conversational retrieval chain.
        result = qa_chain.invoke({"query": query})
        
        return result["result"]
    except Exception as e:
        print(f"Error in get_rag_response: {e}")
        return "An error occurred while processing your RAG query."

if __name__ == "__main__":
    app.run(debug=True)