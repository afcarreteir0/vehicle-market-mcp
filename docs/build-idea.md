# Motorcycle Deal Finder - Build Plan

## Project Overview
An automated agent that searches motorcycle marketplaces monthly, identifies good deals based on your criteria, and emails you a curated report. Built with PydanticAI and designed to run locally with Ollama.

## Core Architecture
### 1. Agent Configuration

Framework: PydanticAI for structured agent workflows
LLM: HuggingFace - Qwen/Qwen2.5-7B-Instruct
Execution: scheduled task with Airflow or Prefect
Output: Email summary with findings

### 2. Key Components
A. Marketplace Scraper Module

Support for multiple marketplaces (OLX, Standvirtual, CustoJusto, etc.)
Configurable search parameters
Rate limiting and respectful scraping
HTML parsing and data extraction

B. Deal Analysis Agent

Evaluate listings against criteria
Price comparison and market analysis
Condition assessment from descriptions
Red flag detection (suspicious listings)

C. Filtering System

Price range: Min/max budget
Year: Minimum manufacturing year
Mileage: Maximum acceptable kilometers
Brand/Model: Specific preferences
Location: Geographic constraints
Condition: Accident-free, single owner, etc.

D. Email Notification System

HTML formatted email with listings
Include images, links, and key details
Summary statistics and recommendations
Only send if good deals are found